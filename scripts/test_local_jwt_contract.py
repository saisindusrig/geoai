"""Run the existing JWT decoder with synthetic settings, without app/DB imports."""
import ast
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO/'backend/.venv/Lib/site-packages'))
from jose import jwt, JWTError
from fastapi import HTTPException

SECRET = 'synthetic-jwt-contract-only-' * 3
source = ast.parse((REPO/'backend/app/core/security.py').read_text())
function = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == 'decode_token')
settings = SimpleNamespace(ENVIRONMENT='development', APP_SECRET=SECRET)
namespace = dict(settings=settings, jwt=jwt, JWTError=JWTError, HTTPException=HTTPException,
                 ALGORITHM='HS256', is_secure_environment=lambda value: value in ('staging', 'production'))
exec(compile(ast.Module(body=[function], type_ignores=[]), '<existing JWT decoder>', 'exec'), namespace)


class LocalJWT(unittest.TestCase):
    def setUp(self):
        settings.ENVIRONMENT = 'development'

    def token(self, payload, secret=SECRET, algorithm='HS256'):
        return jwt.encode(payload, secret, algorithm=algorithm)

    def reject(self, token, status=401):
        with self.assertRaises(HTTPException) as error:
            namespace['decode_token'](token)
        self.assertEqual(error.exception.status_code, status)

    def test_valid_identity(self):
        self.assertEqual(namespace['decode_token'](self.token({'sub': '7', 'exp': int(time.time())+60})), 7)

    def test_expired_identity(self):
        self.reject(self.token({'sub': '7', 'exp': 1}))

    def test_missing_expiration(self):
        self.reject(self.token({'sub': '7'}))

    def test_wrong_signature(self):
        self.reject(self.token({'sub': '7', 'exp': int(time.time())+60}, 'wrong-synthetic-secret'))

    def test_wrong_algorithm(self):
        self.reject(self.token({'sub': '7', 'exp': int(time.time())+60}, algorithm='HS512'))

    def test_malformed_or_invalid_subject(self):
        for token in ('malformed', self.token({'sub': 'invalid', 'exp': int(time.time())+60})):
            self.reject(token)

    def test_protected_environment_cannot_use_legacy_tokens(self):
        settings.ENVIRONMENT = 'staging'
        self.reject(self.token({'sub': '7', 'exp': int(time.time())+60}), 403)


if __name__ == '__main__':
    unittest.main()
