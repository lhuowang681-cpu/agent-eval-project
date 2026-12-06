"""Read-only batch analysis of confirmed diagnostics; no scoring writes."""
import json,sys
from failure_analysis import build_report
MAX_BYTES=16*1024*1024
def main():
    try:
        raw=sys.stdin.buffer.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError('input_limit')
        value=json.loads(raw.decode('utf-8'),parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        if not isinstance(value,dict) or set(value)-{'items','environment'}:raise ValueError('invalid_request')
        result=build_report(value.get('items'),value.get('environment'))
        data=json.dumps(result,ensure_ascii=True,allow_nan=False)
        if len(data.encode())>MAX_BYTES:raise ValueError('output_limit')
        print(data);return 0
    except (ValueError,KeyError,TypeError,OverflowError):
        print(json.dumps({'error':'invalid_batch_analysis_request'}));return 1
if __name__=='__main__':raise SystemExit(main())
