from collections.abc import Iterator
from typing import Literal, overload

class S3Paginator:
    def paginate(self, **kwargs: object) -> Iterator[dict[str, object]]: ...

class S3Client:
    def upload_file(
        self,
        Filename: str,
        Bucket: str,
        Key: str,
        *,
        ExtraArgs: dict[str, object] | None = None,
        Callback: object | None = None,
        Config: object | None = None,
    ) -> None: ...
    def download_file(
        self,
        Bucket: str,
        Key: str,
        Filename: str,
        *,
        ExtraArgs: dict[str, object] | None = None,
        Callback: object | None = None,
        Config: object | None = None,
    ) -> None: ...
    def get_paginator(self, operation_name: Literal["list_objects_v2", "list_objects"]) -> S3Paginator: ...
    def delete_object(self, *, Bucket: str, Key: str, **kwargs: object) -> dict[str, object]: ...

@overload
def client(service_name: Literal["s3"], **kwargs: object) -> S3Client: ...
@overload
def client(service_name: str, **kwargs: object) -> object: ...
