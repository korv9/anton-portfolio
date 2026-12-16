"""Use the real release builder against an in-memory conditional object store."""
import io
import json

import pytest
from botocore.exceptions import ClientError
from helpers.publish import release

GROUP = "fixture"
SPEC = {"schema_version": 2, "files": ["ads.json"]}


class Bucket:
    def __init__(self):
        self.objects = {}
        self.writes = []
        self.fail_at = None

    def get_object(self, *, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        body = self.objects[Key]
        return {"Body": io.BytesIO(body), "ETag": release.digest(body)}

    def put_object(self, *, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **kwargs):
        if self.fail_at and self.fail_at in Key:
            raise TimeoutError(Key)
        if Key in self.objects:
            assert Key == release.CURRENT and IfMatch == release.digest(self.objects[Key])
        else:
            assert IfNoneMatch == "*"
        self.objects[Key] = Body
        self.writes.append(Key)


def publish(bucket, root, value, *, stage=False):
    (root / "ads.json").write_bytes(release.encoded([value]))
    return release.publish(bucket, "b", GROUP, root, SPEC, code_sha="a" * 40, stage_only=stage)


@pytest.mark.parametrize("failure", ["/files/", "/indexes/", "/manifest.json", release.CURRENT])
def test_failure_keeps_live_release_and_retry_is_idempotent(tmp_path, failure):
    s3 = Bucket()
    publish(s3, tmp_path, 1)
    original = s3.objects[release.CURRENT]
    s3.fail_at = failure
    with pytest.raises(TimeoutError):
        publish(s3, tmp_path, 2)
    assert s3.objects[release.CURRENT] == original

    s3.fail_at = None
    updated = publish(s3, tmp_path, 2)
    assert s3.objects[release.CURRENT] != original
    assert s3.writes[-1] == release.CURRENT
    s3.writes.clear()
    assert publish(s3, tmp_path, 2) == updated
    assert not s3.writes


@pytest.mark.parametrize("kind", ["/files/", "/indexes/"])
def test_corrupt_staged_release_cannot_go_live(tmp_path, kind):
    s3 = Bucket()
    publish(s3, tmp_path, 1)
    original = s3.objects[release.CURRENT]
    staged = publish(s3, tmp_path, 2, stage=True)
    damaged = next(key for key in s3.objects if staged["release"] in key and kind in key)
    s3.objects[damaged] = b"corrupt"
    with pytest.raises(ValueError, match="Payload verification failed"):
        publish(s3, tmp_path, 2)
    assert s3.objects[release.CURRENT] == original


@pytest.mark.parametrize("operation", ["rollback", "publish"])
def test_intervening_publish_wins_during_verification(tmp_path, monkeypatch, operation):
    s3 = Bucket()
    first = publish(s3, tmp_path, 1)["groups"][GROUP]["release"]
    publish(s3, tmp_path, 2)
    previous = s3.objects[release.CURRENT]
    publish(s3, tmp_path, 3)
    newer = s3.objects[release.CURRENT]
    s3.objects[release.CURRENT] = previous
    read = s3.get_object

    def change_during_readback(*, Bucket, Key):
        if first in Key:
            s3.objects[release.CURRENT] = newer
        return read(Bucket=Bucket, Key=Key)

    monkeypatch.setattr(s3, "get_object", change_during_readback)
    with pytest.raises(ValueError, match="Concurrent writer changed group"):
        if operation == "rollback":
            release.rollback(s3, "b", GROUP, first)
        else:
            publish(s3, tmp_path, 1)
    assert s3.objects[release.CURRENT] == newer


def test_schema_failure_does_not_log_record(tmp_path):
    schema = tmp_path / "schema.json"
    schema.write_text('{"type":"array"}')
    (tmp_path / "ads.json").write_text('{"private":"not-for-logs"}')
    with pytest.raises(ValueError, match="ads.json: JSON Schema") as error:
        release.prepare(tmp_path, SPEC | {"schemas": {"ads.json": str(schema)}}, GROUP)
    assert "not-for-logs" not in str(error.value)


def test_staged_manifest_with_missing_index_cannot_be_activated(tmp_path):
    s3 = Bucket()
    staged = publish(s3, tmp_path, 1, stage=True)
    manifest = json.loads(s3.objects[staged["key"]])
    s3.objects[staged["key"]] = release.encoded(manifest | {"indexes": {}})
    with pytest.raises(ValueError, match="indexes do not cover"):
        publish(s3, tmp_path, 1)
    assert release.CURRENT not in s3.objects


def test_retire_does_not_retry_over_a_new_publication(tmp_path, monkeypatch):
    s3 = Bucket()
    publish(s3, tmp_path, 1)
    original = s3.objects[release.CURRENT]
    publish(s3, tmp_path, 2)
    newer = s3.objects[release.CURRENT]
    s3.objects[release.CURRENT] = original

    def concurrent_write(**kwargs):
        s3.objects[release.CURRENT] = newer
        raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", concurrent_write)
    monkeypatch.setattr(release.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="Concurrent writer changed group"):
        release.activate(s3, "b", {}, retired=(GROUP,))
    assert s3.objects[release.CURRENT] == newer
