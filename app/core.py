import re
from contextlib import contextmanager


class WorkbenchError(Exception):
    status = 400
    code = 'invalid_request'


class InvalidInput(WorkbenchError):
    pass


class Conflict(WorkbenchError):
    status = 409
    code = 'conflict'


class NotFound(WorkbenchError):
    status = 404
    code = 'not_found'


class Unprocessable(WorkbenchError):
    status = 422
    code = 'unprocessable'


@contextmanager
def transaction(db, *, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def fields(value, *required, optional=()):
    if not isinstance(value, dict):
        raise InvalidInput('Expected a JSON object')
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        raise InvalidInput(f'Missing fields {sorted(missing)}, unexpected fields {sorted(extra)}')
    return value


def number(value, name, minimum=0):
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise InvalidInput(f'{name} must be an integer of at least {minimum}')
    return value


def identifier(value, name):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', value):
        raise InvalidInput(f'Invalid {name}')
    return value


def nonempty_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise InvalidInput(f'{name} must contain text')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise InvalidInput(f'{name} must be valid Unicode') from exc
    return value


def array(value, name):
    if not isinstance(value, list):
        raise InvalidInput(f'{name} must be an array')
    return value
