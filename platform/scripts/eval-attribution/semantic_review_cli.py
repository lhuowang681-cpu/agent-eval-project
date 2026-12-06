"""One fixed local semantic review request; never generates a candidate."""
import json
import sys
from adapter import validate
from semantic_review import review_semantic

def main():
    try:
        raw = sys.stdin.buffer.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:raise ValueError('input_limit')
        value = json.loads(raw.decode('utf-8'), parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        if not isinstance(value, dict) or set(value) != {'trajectory', 'candidate'}:raise ValueError('invalid_request')
        validate(value['trajectory'])
        output = review_semantic(value['trajectory'], value['candidate'])
        print(json.dumps(output, ensure_ascii=True, allow_nan=False))
        return 0
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        print(json.dumps({'error': 'invalid_semantic_review_request'}))
        return 1

if __name__ == '__main__':raise SystemExit(main())
