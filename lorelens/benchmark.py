import argparse
import csv
import sys
import time
from pathlib import Path

from PIL import Image

from .core import MODELS, LocalClient, load_profile, prepare_image


def run_benchmark(manifest, model, output):
    with manifest.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if not {'id', 'text', 'image'}.issubset(reader.fieldnames or []):
            raise ValueError('The manifest needs id, text and image columns.')
        samples = list(reader)
    ids = [sample['id'] for sample in samples]
    if not ids or any(not sample_id or not sample_id.strip() for sample_id in ids) or len(set(ids)) != len(ids):
        raise ValueError('Use a nonempty manifest with a unique ID for each sample.')
    if any(not (sample['text'] or sample['image']) for sample in samples):
        raise ValueError('Each sample needs pasted text, an image path, or both.')

    client = LocalClient()
    if model not in client.models():
        raise RuntimeError(f'{model} is not installed in local Ollama.')
    profile = load_profile()
    fields = ('id', 'model', 'status', 'seconds', 'source', 'translation', 'missing_terms', 'error')
    errors = 0
    with output.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for sample in samples:
            row = {'id': sample['id'], 'model': model}
            try:
                image = prepare_image(manifest.parent / sample['image']) if sample['image'] else None
                started = time.monotonic()
                result = client.translate_result(model, profile, text=sample['text'] or '', image=image)
                row.update(status=result.status, seconds=f'{time.monotonic() - started:.3f}',
                           source=result.source, translation=result.translation,
                           missing_terms=', '.join(result.missing_terms))
            except (OSError, RuntimeError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
                row.update(status='error', error=str(error))
                errors += 1
            for field, value in row.items():
                if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
                    row[field] = "'" + value
            writer.writerow(row)
            stream.flush()
    return len(samples), errors


def main():
    parser = argparse.ArgumentParser(description='Benchmark local LoreLens translation on your own inputs.')
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--model', choices=MODELS, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        count, errors = run_benchmark(args.manifest, args.model, args.output)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(f'{count} samples, {errors} errors. Results in {args.output}')
    return int(errors > 0)


if __name__ == '__main__':
    sys.exit(main())
