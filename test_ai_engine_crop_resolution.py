import os
import unittest

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vedanta.settings')
import django
django.setup()

from vedanta.ai_engine import (
    clean_label_name,
    crop_from_overlapping_marker,
    is_crop_marker_label,
)


class CropResolutionTests(unittest.TestCase):
    def test_generic_disease_uses_overlapping_crop_marker(self):
        label, species = clean_label_name('bell_pepper_leaf', 'plant_disease_best')
        self.assertEqual(species, 'Bell Pepper')
        self.assertTrue(is_crop_marker_label('bell_pepper_leaf', 'plant_disease_best', species))
        disease = {'x1': 20, 'y1': 20, 'x2': 60, 'y2': 60,
                   'species': 'Crop', 'crop_family': 'Crop', 'model_name': 'plant_disease_best'}
        marker = {'x1': 0, 'y1': 0, 'x2': 100, 'y2': 100,
                  'species': 'Bell Pepper', 'crop_family': 'Bell Pepper', 'model_name': 'plant_disease_best'}
        self.assertEqual(crop_from_overlapping_marker(disease, [marker]),
                         ('Bell Pepper', 'Bell Pepper'))

    def test_ambiguous_or_unrelated_crop_markers_do_not_guess(self):
        disease = {'x1': 20, 'y1': 20, 'x2': 60, 'y2': 60,
                   'species': 'Crop', 'crop_family': 'Crop', 'model_name': 'plant_disease_best'}
        pepper = {'x1': 0, 'y1': 0, 'x2': 100, 'y2': 100,
                  'species': 'Bell Pepper', 'crop_family': 'Bell Pepper', 'model_name': 'plant_disease_best'}
        tomato = {**pepper, 'species': 'Tomato', 'crop_family': 'Tomato'}
        unrelated_model = {**pepper, 'model_name': 'tomato_disease'}
        self.assertIsNone(crop_from_overlapping_marker(disease, [pepper, tomato]))
        self.assertIsNone(crop_from_overlapping_marker(disease, [unrelated_model]))
        self.assertFalse(is_crop_marker_label('bacterial_spot', 'plant_disease_best', 'Crop'))


if __name__ == '__main__':
    unittest.main()
