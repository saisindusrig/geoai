"""Owner-scoped immutable Linux file adapter. Not admitted by runtime factories.

Receipt persistence/publication and Linux qualification remain mandatory. No
listing, deletion, public URLs, overwrite, symlink following or local fallback.
"""
import hashlib
import os
from pathlib import PurePosixPath
import re
import stat

MAX_BYTES=16*1024*1024
class PrivateFileError(RuntimeError):pass

class PrivateLocal:
    def __init__(self, root, namespace, authorize):
        p=PurePosixPath(root)
        if p.anchor!='/' or '..' in p.parts or len(p.parts)<3 or not re.fullmatch(r'struvocivil_[a-z][a-z0-9_]{2,48}',namespace):
            raise PrivateFileError('PRIVATE_ROOT_REQUIRED')
        self.root,self.namespace,self.authorize=p,namespace,authorize

    def _owned(self,db,user,project,key):
        if (type(user)!=int or user<1 or type(project)!=int or project<1 or not isinstance(key,str)
            or len(key)>512 or not key.startswith(f'projects/{project}/')
            or not re.fullmatch(r'[A-Za-z0-9_./-]+',key) or any(x in ('','.','..') for x in key.split('/'))):
            raise PrivateFileError('INVALID_OBJECT_IDENTITY')
        self.authorize(project,db,user)  # Must run before any filesystem call.
        return [self.namespace,*key.split('/')]

    def _parent(self,parts,create):
        if os.name!='posix' or os.open not in os.supports_dir_fd or not hasattr(os,'O_NOFOLLOW'):
            raise PrivateFileError('LINUX_FILESYSTEM_NOT_QUALIFIED')
        flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
        fd=os.open('/',flags)
        try:
            for part in self.root.parts[1:]:
                child=os.open(part,flags,dir_fd=fd);os.close(fd);fd=child
                s=os.fstat(fd)
                if s.st_uid not in (0,os.geteuid()) or s.st_mode&0o022:raise PrivateFileError('UNTRUSTED_ROOT_ANCESTOR')
            s=os.fstat(fd)
            if s.st_uid!=os.geteuid() or s.st_mode&0o077:raise PrivateFileError('PRIVATE_ROOT_PERMISSIONS_REQUIRED')
            for part in parts[:-1]:
                if create:
                    try:os.mkdir(part,0o700,dir_fd=fd);os.fsync(fd)
                    except FileExistsError:pass
                child=os.open(part,flags,dir_fd=fd);os.close(fd);fd=child
                s=os.fstat(fd)
                if s.st_uid!=os.geteuid() or s.st_mode&0o077:raise PrivateFileError('PRIVATE_DIRECTORY_PERMISSIONS_REQUIRED')
            return fd
        except BaseException:
            os.close(fd);raise

    def write(self,db,user,project,key,data,content_type='application/octet-stream'):
        parts=self._owned(db,user,project,key)
        if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES:raise PrivateFileError('OBJECT_SIZE_REJECTED')
        parent=fd=None
        try:
            parent=self._parent(parts,True)
            fd=os.open(parts[-1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
            view=memoryview(data)
            while view:
                n=os.write(fd,view)
                if n<=0:raise PrivateFileError('OBJECT_WRITE_UNCONFIRMED')
                view=view[n:]
            os.fsync(fd);os.fsync(parent)
            sha=hashlib.sha256(data).hexdigest()
            # Content-addressed immutable generation survives verified restore.
            return {'key':key,'generation':'local-sha256:'+sha,'sha256':sha,'url':'/files/'+key}
        except OSError:raise PrivateFileError('OBJECT_WRITE_UNCONFIRMED') from None
        finally:
            if fd is not None:os.close(fd)
            if parent is not None:os.close(parent)

    def read(self,db,user,project,key,generation,sha256):
        parts=self._owned(db,user,project,key)
        if not isinstance(sha256,str) or not re.fullmatch(r'[a-f0-9]{64}',sha256) or generation!='local-sha256:'+sha256:
            raise PrivateFileError('EXACT_LOCAL_RECEIPT_REQUIRED')
        parent=fd=None
        try:
            parent=self._parent(parts,False)
            fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent);s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=os.geteuid() or s.st_mode&0o077 or not 0<s.st_size<=MAX_BYTES:
                raise PrivateFileError('OBJECT_IDENTITY_REJECTED')
            chunks=[];size=0
            while size<=MAX_BYTES:
                chunk=os.read(fd,min(65536,MAX_BYTES+1-size))
                if not chunk:break
                chunks.append(chunk);size+=len(chunk)
            data=b''.join(chunks)
            if len(data)!=s.st_size or hashlib.sha256(data).hexdigest()!=sha256:raise PrivateFileError('OBJECT_INTEGRITY_REJECTED')
            return data
        except OSError:raise PrivateFileError('OBJECT_UNAVAILABLE') from None
        finally:
            if fd is not None:os.close(fd)
            if parent is not None:os.close(parent)
