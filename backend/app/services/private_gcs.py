"""Prepared private-object boundary; runtime factory remains qualification-blocked.

Explicit SDK client injection permits offline tests, not a new public API.
Every object operation reuses server-side project ownership; no signed/public
URLs, listing, deletion, overwrite, automatic bucket creation or ambient ADC.
"""
import hashlib
import re
from urllib.parse import quote

from fastapi import HTTPException
from app.core.config import settings
from app.core.startup_security import enforce_qualified_dependencies

MAX_BYTES = 16 * 1024 * 1024


def runtime_store():
    enforce_qualified_dependencies(settings)
    raise HTTPException(503, 'Private storage identity and IAM are not qualified')


class PrivateGCS:
    def __init__(self, client, bucket, namespace, authorize):
        if (getattr(client, 'project', None) != 'struvocivil-918c9'
                or not re.fullmatch(r'struvocivil-[a-z0-9-]{3,50}', bucket)
                or not re.fullmatch(r'struvocivil_[a-z][a-z0-9_]{2,48}', namespace)):
            raise HTTPException(503, 'Explicit isolated private storage is required')
        self.client, self.bucket_name, self.namespace = client, bucket, namespace
        self.authorize = authorize

    def _owned_key(self, db, user_id, project_id, key):
        if (type(user_id) is not int or user_id <= 0 or type(project_id) is not int or project_id <= 0
                or not isinstance(key, str) or len(key) > 512
                or not key.startswith(f'projects/{project_id}/')
                or any(c in key for c in ('\\', '%', '?', '#', '\x00', ':'))
                or any(p in {'', '.', '..'} for p in key.split('/'))
                or not re.fullmatch(r'[A-Za-z0-9_./-]+', key)):
            raise HTTPException(400, 'Invalid project object identity')
        self.authorize(project_id, db, user_id)  # Before any bucket/object access.
        return self.namespace + '/' + key

    def _private_bucket(self):
        bucket = self.client.bucket(self.bucket_name)
        bucket.reload(timeout=3, retry=None)
        iam = bucket.iam_configuration
        if (bucket.name != self.bucket_name or bucket.location.lower() != 'asia-south1'
                or iam.uniform_bucket_level_access_enabled is not True
                or iam.public_access_prevention != 'enforced'):
            raise HTTPException(503, 'Private bucket policy is unavailable or unsafe')
        return bucket

    def write(self, db, user_id, project_id, key, data, content_type='application/octet-stream'):
        object_key = self._owned_key(db, user_id, project_id, key)
        if not isinstance(data, bytes) or not 0 < len(data) <= MAX_BYTES:
            raise HTTPException(413, 'Object size is outside the permitted limit')
        # Existing format-specific upload/parser validation remains required at
        # the calling route; caller MIME never grants active browser content.
        digest = hashlib.sha256(data).hexdigest()
        try:
            blob = self._private_bucket().blob(object_key)
            blob.metadata = {'sha256': digest, 'project_id': str(project_id)}
            blob.upload_from_string(data, content_type='application/octet-stream',
                                    if_generation_match=0, checksum='crc32c', timeout=3, retry=None)
            if not blob.generation:
                raise HTTPException(503, 'Private object publication is unconfirmed')
            return {'key': key, 'generation': str(blob.generation), 'sha256': digest,
                    'url': '/files/' + quote(key, safe='/')}
        except HTTPException:
            raise
        except Exception:
            # No retry on uncertain publication; no local fallback or overwrite.
            raise HTTPException(503, 'Private object publication failed or is unconfirmed') from None

    def read(self, db, user_id, project_id, key, generation, sha256):
        object_key = self._owned_key(db, user_id, project_id, key)
        if (not re.fullmatch(r'[1-9][0-9]{0,24}', str(generation))
                or not isinstance(sha256, str) or not re.fullmatch(r'[a-f0-9]{64}', sha256)):
            raise HTTPException(400, 'Exact saved object generation and hash are required')
        try:
            blob = self._private_bucket().blob(object_key, generation=int(generation))
            blob.reload(timeout=3, retry=None)
            if (blob.size is None or not 0 < blob.size <= MAX_BYTES
                    or str(blob.generation) != str(generation)):
                raise HTTPException(503, 'Saved object identity or size is invalid')
            data = blob.download_as_bytes(start=0, end=MAX_BYTES, if_generation_match=int(generation),
                                          checksum='crc32c', timeout=3, retry=None)
            if len(data) != blob.size or hashlib.sha256(data).hexdigest() != sha256:
                raise HTTPException(503, 'Saved object integrity check failed')
            return data
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, 'Private object is unavailable') from None
