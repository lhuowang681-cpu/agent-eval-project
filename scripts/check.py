"""Run the supported offline checks without database or model access."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUITES = [
    ('diagnostics', ['-m', 'unittest', 'test_review', 'test_system']),
    ('experiments/postgres-acceptance', ['test_quality.py']),
    ('experiments/model-smoke', ['test_results.py']),
    ('platform/scripts/eval-attribution', ['-m', 'unittest', 'test_adapter', 'test_evidence_review',
                                        'test_selected_five_dimensions', 'test_review_five_dimensions', 'test_failure_analysis',
                                        'test_semantic_review', 'test_unified_pipeline']),
    ('datasets/diagnostic_eval_v1', ['scripts/test_dataset.py']),
]


def main():
    for directory, args in SUITES:
        print(f'Checking {directory}', flush=True)
        subprocess.run([sys.executable, '-B', *args], cwd=ROOT / directory, check=True)
    print('All offline suites passed; per-suite test counts are recorded above.')


if __name__ == '__main__':
    main()
