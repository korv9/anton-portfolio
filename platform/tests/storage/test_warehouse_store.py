"""Raw-file sync with R2: the stored bytes match their SHA-256 metadata, and a restore that does
not match never replaces the local copy."""
from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path

import duckdb
import pytest
from botocore.response import StreamingBody
from helpers.storage import rawstore, upload, warehouse_store

KEY = "warehouse/raw/job_ats/_manifest.jsonl"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Body(io.BytesIO):
    def iter_chunks(self, size):
        return iter(lambda: self.read(size), b"")


class FakeS3:
    """`listed`/`headed` may be older than `stored`, the version a GET serves."""

    class exceptions:
        class ClientError(Exception):
            def __init__(self, code="404"):
                self.response = {"Error": {"Code": code}}

    def __init__(self, stored=None, meta=None, listed=None, headed=None):
        self.stored, self.meta = stored, meta
        self.listed = listed if listed is not None else stored
        self.headed = headed if headed is not None else meta
        self.uploads: dict[str, tuple[bytes, str]] = {}
        self.on_upload = None
        self.heads = 0

    def get_paginator(self, _):
        fake = self

        class Pages:
            def paginate(self, Bucket, Prefix):
                return [{"Contents": [{"Key": KEY, "Size": len(fake.listed)}]}]
        return Pages()

    def head_object(self, Bucket, Key):
        self.heads += 1
        if Key in self.uploads:
            data, digest = self.uploads[Key]
            return {"ContentLength": len(data), "Metadata": {"sha256": digest}, "ETag": '"new"'}
        if Key != KEY or self.stored is None:
            raise self.exceptions.ClientError()
        return {"ContentLength": len(self.listed), "Metadata": {"sha256": self.headed}, "ETag": '"old"'}

    def get_object(self, Bucket, Key):
        return {"Body": Body(self.stored), "ContentLength": len(self.stored),
                "Metadata": {"sha256": self.meta}}

    def put_object(self, *, Bucket, Key, Body, Metadata, **condition):
        if Key == KEY and self.stored is not None:
            assert condition == {"IfMatch": '"old"'}
        else:
            assert condition == {"IfNoneMatch": "*"}
        if self.on_upload:
            self.on_upload()
        self.uploads[Key] = (Body.read(), Metadata["sha256"])


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(warehouse_store, "RAW", tmp_path / "raw")
    monkeypatch.setattr(rawstore, "RAW", tmp_path / "raw")
    return tmp_path / "raw"


def test_valid_object_restores(raw):
    data = b'{"path": "a"}\n'
    s3 = FakeS3(data, sha(data))
    assert warehouse_store.pull_tree(s3, "b", "raw", "job_ats") == 1
    assert s3.heads == 0
    assert (raw / "job_ats" / "_manifest.jsonl").read_bytes() == data
    assert warehouse_store.pull_tree(s3, "b", "raw", "job_ats") == 0
    assert s3.heads == 1


def test_object_replaced_after_listing_restores_the_served_version(raw):
    old, new = b'{"path": "a"}\n', b'{"path": "a"}\n{"path": "b"}\n'
    s3 = FakeS3(new, sha(new), listed=old, headed=sha(old))
    (raw / "job_ats").mkdir(parents=True)
    (raw / "job_ats" / "_manifest.jsonl").write_bytes(b"x" * len(old))
    assert warehouse_store.pull_tree(s3, "b", "raw", "job_ats") == 1
    assert s3.heads == 1
    assert (raw / "job_ats" / "_manifest.jsonl").read_bytes() == new


def test_wrong_digest_fails_and_keeps_the_verified_local_copy(raw):
    local = raw / "job_ats" / "_manifest.jsonl"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"verified\n")
    # The incident: metadata names the first line, the body holds one more.
    first, body = b"line one\n", b"line one\nline two\n"
    with pytest.raises(ValueError, match="SHA-256 mismatch") as error:
        warehouse_store.pull_tree(FakeS3(body, sha(first)), "b", "raw", "job_ats")
    assert "size mismatch" not in str(error.value)
    assert local.read_bytes() == b"verified\n"
    assert not list(local.parent.glob("*.tmp"))
    assert KEY not in warehouse_store.read_pulled(raw)


def test_missing_checksum_is_not_a_verified_restore(raw):
    with pytest.raises(ValueError, match="no SHA-256 metadata"):
        warehouse_store.pull_tree(FakeS3(b"body"), "b", "raw", "job_ats")
    assert not (raw / "job_ats" / "_manifest.jsonl").exists()
    assert KEY not in warehouse_store.read_pulled(raw)


def test_short_body_is_reported_as_size_mismatch(raw):
    data = b"line one\nline two\n"
    s3 = FakeS3(data, sha(data))
    s3.get_object = lambda **_: {"Body": Body(data[:5]), "ContentLength": len(data),
                                 "Metadata": {"sha256": sha(data)}}
    with pytest.raises(ValueError, match="size mismatch"):
        warehouse_store.pull_tree(s3, "b", "raw", "job_ats")


def test_push_uploads_the_bytes_it_hashed_while_the_file_grows(raw):
    manifest = raw / "job_ats" / "_manifest.jsonl"
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes(b"line one\n")
    s3 = FakeS3()

    def append_during_upload():
        with manifest.open("ab") as handle:
            handle.write(b"line two\n")
    s3.on_upload = append_during_upload
    warehouse_store.push_tree(s3, "b", "raw", "job_ats")
    body, digest = s3.uploads[KEY]
    assert sha(body) == digest


def test_conditional_replace_and_identical_rerun(raw):
    s3 = FakeS3(b"old\n", sha(b"old\n"))
    warehouse_store.pull_tree(s3, "b", "raw")
    (raw / "job_ats" / "_manifest.jsonl").write_bytes(b"new\n")
    assert warehouse_store.push_tree(s3, "b", "raw") == (1, 1, 4, [])
    assert s3.uploads[KEY] == (b"new\n", sha(b"new\n"))
    assert warehouse_store.push_tree(s3, "b", "raw") == (1, 0, 0, [])


@pytest.mark.parametrize("ledger", [None, "torn", "changed"])
def test_refuse_divergent_remote_without_matching_pull(raw, ledger):
    s3 = FakeS3(b"remote\n", sha(b"remote\n"))
    (raw / "job_ats").mkdir(parents=True)
    (raw / "job_ats" / "_manifest.jsonl").write_bytes(b"mine\n")
    if ledger == "torn":
        warehouse_store.pulled_path(raw).write_text("{")
    if ledger == "changed":
        warehouse_store.write_pulled(raw, {KEY: sha(b"old\n")})
    assert warehouse_store.push_tree(s3, "b", "raw")[-1] == [KEY]
    assert not s3.uploads


@pytest.mark.parametrize("existing", [True, False])
def test_race_after_head_blocks_checkpoint_even_across_cli_paths(raw, monkeypatch, existing):
    s3 = FakeS3(b"old\n", sha(b"old\n")) if existing else FakeS3()
    if existing:
        warehouse_store.pull_tree(s3, "b", "raw")
    (raw / "job_ats").mkdir(parents=True, exist_ok=True)
    (raw / "job_ats" / "_manifest.jsonl").write_bytes(b"mine\n")
    (raw / "_state").mkdir()
    (raw / "_state" / "checkpoints.json").write_bytes(b"{}")

    def concurrent_write():
        raise s3.exceptions.ClientError("PreconditionFailed")

    s3.on_upload = concurrent_write
    monkeypatch.setattr(upload, "client", lambda: (s3, "b"))
    monkeypatch.setattr(sys, "argv", ["sync", "push", "--only", "raw", "--path", "_state", "--path", "job_ats"])
    with pytest.raises(SystemExit, match=KEY):
        warehouse_store.main()
    assert s3.heads == 1
    assert not s3.uploads
    assert warehouse_store.read_pulled(raw).get(KEY) == s3.meta


def test_interrupted_upload_does_not_promote_state(raw):
    (raw / "job_ats").mkdir(parents=True)
    (raw / "_state").mkdir()
    for path in ["job_ats/jobs.json", "job_ats/_manifest.jsonl", "job_ats/status.json", "_state/checkpoints.json"]:
        (raw / path).write_bytes(b"{}\n")
    s3 = FakeS3()

    def interrupt():
        raise TimeoutError

    s3.on_upload = interrupt
    with pytest.raises(TimeoutError):
        warehouse_store.push_tree(s3, "b", "raw")
    assert s3.heads == 1
    assert warehouse_store.read_pulled(raw) == {}
    s3.on_upload = None
    assert warehouse_store.push_tree(s3, "b", "raw") == (4, 4, 12, [])
    assert list(s3.uploads) == ["warehouse/raw/job_ats/jobs.json", KEY, "warehouse/raw/job_ats/status.json",
                                "warehouse/raw/_state/checkpoints.json"]


def test_stale_checksum_metadata_with_different_size_is_not_an_upload_hit(raw):
    (raw / "job_ats").mkdir(parents=True)
    (raw / "job_ats" / "_manifest.jsonl").write_bytes(b"old\n")
    s3 = FakeS3(b"old\nnew\n", sha(b"old\n"))
    with pytest.raises(ValueError, match="size disagrees"):
        warehouse_store.push_tree(s3, "b", "raw")
    assert not s3.uploads


def test_missing_previously_pulled_manifest_blocks_data_and_state(raw):
    s3 = FakeS3(b"{}\n", sha(b"{}\n"))
    warehouse_store.pull_tree(s3, "b", "raw")
    (raw / "job_ats" / "_manifest.jsonl").unlink()
    (raw / "job_ats" / "state.json").write_bytes(b"{}")
    assert warehouse_store.push_tree(s3, "b", "raw", "job_ats")[-1] == [KEY]
    assert not s3.uploads


def test_overlapping_cli_paths_transfer_once(raw, monkeypatch):
    s3 = FakeS3()
    (raw / "job_ats").mkdir(parents=True)
    (raw / "job_ats" / "_manifest.jsonl").write_bytes(b"{}\n")
    monkeypatch.setattr(upload, "client", lambda: (s3, "b"))
    monkeypatch.setattr(sys, "argv", ["sync", "push", "--only", "raw", "--path", "job_ats/_manifest.jsonl",
                                      "--path", "job_ats", "--path", "job_ats"])
    assert warehouse_store.main() == 0
    assert s3.heads == 1
    assert list(s3.uploads) == [KEY]


def test_failed_pull_does_not_advance_local_cursor(raw):
    cursor = raw / "_state" / "checkpoints.json"
    cursor.parent.mkdir(parents=True)
    cursor.write_bytes(b"before")
    s3 = FakeS3(b"bad", sha(b"other"))
    s3.get_paginator = lambda _: s3
    s3.paginate = lambda **_: [{"Contents": [{"Key": "warehouse/raw/_state/checkpoints.json", "Size": 3},
                                            {"Key": KEY, "Size": 3}]}]
    with pytest.raises(ValueError, match=KEY):
        warehouse_store.pull_tree(s3, "b", "raw")
    assert cursor.read_bytes() == b"before"


def test_manual_warehouse_backup_and_verified_streaming_restore(tmp_path, monkeypatch):
    database = tmp_path / "example.duckdb"
    monkeypatch.setattr(warehouse_store, "DATABASE", database)
    monkeypatch.setattr(warehouse_store, "git_commit", lambda: "a" * 40)
    with duckdb.connect(str(database)) as conn:
        conn.execute("create table ads as select 42 as id")
    original = database.read_bytes()

    class Backup:
        def upload_file(self, path, bucket, key, ExtraArgs):
            self.packed = Path(path).read_bytes()
            self.meta = ExtraArgs["Metadata"]

        def put_object(self, *, Key, Body, **kwargs):
            self.manifest = json.loads(Body)

        def get_object(self, *, Bucket, Key):
            return {"Body": StreamingBody(io.BytesIO(self.packed), len(self.packed)), "Metadata": self.meta}

    s3 = Backup()
    warehouse_store.push_db(s3, "b", {})
    assert s3.manifest["sha256"] == s3.meta["sha256"] == sha(original)
    assert s3.manifest["rows_per_schema"] == {"main": 1}
    database.write_bytes(b"local")
    s3.meta["sha256"] = sha(b"different")
    with pytest.raises(SystemExit, match="does not match"):
        warehouse_store.pull_db(s3, "b")
    assert database.read_bytes() == b"local"
    s3.meta["sha256"] = sha(original)
    assert warehouse_store.pull_db(s3, "b")
    assert database.read_bytes() == original

def test_concurrent_delete_does_not_resurrect_stale_data(raw):
    s3 = FakeS3(b"old", sha(b"old"))
    warehouse_store.pull_tree(s3, "b", "raw")
    s3.stored = None
    assert warehouse_store.push_tree(s3, "b", "raw")[-1] == [KEY]
    assert not s3.uploads


def test_interrupted_manifest_append_prevents_always_push(raw, monkeypatch):
    s3 = FakeS3()
    with monkeypatch.context() as patch:
        def interrupt(*args):
            raise OSError("interrupted")

        patch.setattr(rawstore, "append_manifest", interrupt)
        with pytest.raises(OSError):
            rawstore.store("example", "rows.json", b"[]", url="fixture")
    with pytest.raises(ValueError, match="Interrupted raw write"):
        warehouse_store.push_tree(s3, "b", "raw")
    assert not s3.uploads
    path = rawstore.store("example", "rows.json", b"[]", url="fixture")
    path.write_bytes(b"{}")
    with pytest.raises(ValueError, match="differs from its fetch log"):
        warehouse_store.push_tree(s3, "b", "raw")
    assert not s3.uploads
    rawstore.store("example", "rows.json", b"[]", url="fixture")
    assert warehouse_store.push_tree(s3, "b", "raw")[1] == 2


def test_market_upload_orders_manifests_across_sibling_scopes(raw):
    s3 = FakeS3()
    for path in ["market/manifest_stream.json", "stream/ads/x.parquet", "stream/state.json", "_manifest.jsonl"]:
        target = raw / "jobtech" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"{}")
    warehouse_store.push_tree(s3, "b", "raw", ["jobtech/market", "jobtech/stream", "jobtech/_manifest.jsonl"])
    assert list(s3.uploads)[0].endswith("ads/x.parquet")
    assert list(s3.uploads)[-1].endswith("stream/state.json")
