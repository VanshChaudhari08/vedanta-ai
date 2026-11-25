"""Public homepage with the local image examples supplied for the hero stack."""
from pathlib import Path
from django.conf import settings
from django.shortcuts import render


def home(request):
    directory = Path(settings.BASE_DIR) / 'static/home_page_img_examples'
    images = []
    if directory.is_dir():
        for path in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
            if path.is_file() and path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp', '.avif'):
                label = path.stem.replace('_annoted', '').replace('_annotated', '').replace('_', ' ').title()
                images.append({'path': 'home_page_img_examples/' + path.name, 'label': label})
    return render(request, 'public/home.html', {'home_leaf_images': images})
