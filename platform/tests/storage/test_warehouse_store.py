"""Raw-file sync with R2: the stored bytes match their SHA-256 metadata, and a restore that does
not match never replaces the local copy."""
from __future__ import annotations

import hashlib
import io
from typing import ClassVar

import pytest
from helpers.storage import warehouse_store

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
            response: ClassVar[dict] = {"Error": {"Code": "404"}}

    def __init__(self, stored=None, meta=None, listed=None, headed=None):
        self.stored, self.meta = stored, meta
        self.listed = listed if listed is not None else stored
        self.headed = headed if headed is not None else meta
        self.uploads: dict[str, tuple[bytes, str]] = {}
        self.on_upload = None

    def get_paginator(self, _):
        fake = self

        class Pages:
            def paginate(self, Bucket, Prefix):
                return [{"Contents": [{"Key": KEY, "Size": len(fake.listed)}]}]
        return Pages()

    def head_object(self, Bucket, Key):
        if Key in self.uploads or self.stored is None:
            raise self.exceptions.ClientError()
        return {"ContentLength": len(self.listed), "Metadata": {"sha256": self.headed}}

    def get_object(self, Bucket, Key):
        return {"Body": Body(self.stored), "ContentLength": len(self.stored),
                "Metadata": {"sha256": self.meta}}

    def upload_file(self, filename, bucket, key, ExtraArgs=None):
        if self.on_upload:
            self.on_upload()
        with open(filename, "rb") as handle:
            self.uploads[key] = (handle.read(), ExtraArgs["Metadata"]["sha256"])


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(warehouse_store, "RAW", tmp_path / "raw")
    return tmp_path / "raw"


def test_valid_object_restores(raw):
    data = b'{"path": "a"}\n'
    assert warehouse_store.pull_tree(FakeS3(data, sha(data)), "b", "raw", "job_ats") == 1
    assert (raw / "job_ats" / "_manifest.jsonl").read_bytes() == data


def test_object_replaced_after_listing_restores_the_served_version(raw):
    old, new = b'{"path": "a"}\n', b'{"path": "a"}\n{"path": "b"}\n'
    s3 = FakeS3(new, sha(new), listed=old, headed=sha(old))
    assert warehouse_store.pull_tree(s3, "b", "raw", "job_ats") == 1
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
    assert not local.with_name(local.name + ".tmp").exists()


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
