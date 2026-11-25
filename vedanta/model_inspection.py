"""Read-only access to offline inspection results for local model files."""
import json
from pathlib import Path
from django.conf import settings


def manifest_path():
    return Path(settings.BASE_DIR)/'.cache'/'model-metadata.json'


def read_manifest():
    try:
        data=json.loads(manifest_path().read_text(encoding='utf-8'))
        return data['models'] if isinstance(data,dict) and data.get('version')==1 and isinstance(data.get('models'),dict) else {}
    except (OSError,ValueError,TypeError,KeyError):
        return {}


def matching_inspection(path,root,manifest):
    """Invalidate results when a weight file changes; never load weights here."""
    try:
        record=manifest.get(path.relative_to(root).as_posix())
        stat=path.stat()
        if not isinstance(record,dict) or record.get('size')!=stat.st_size or record.get('mtime_ns')!=stat.st_mtime_ns:return None
        if not isinstance(record.get('classes'),list) or not all(isinstance(label,str) for label in record['classes']):return None
        return record
    except (OSError,ValueError):
        return None
