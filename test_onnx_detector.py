import numpy as np
from django.test import SimpleTestCase

from vedanta.onnx_detector import decode, letterbox


class ONNXPostprocessingTests(SimpleTestCase):
    def test_rectangular_letterbox_keeps_rgb_layout_and_stride(self):
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        image[:, :, 2] = 255
        tensor, ratio, padding = letterbox(image)
        self.assertEqual(tensor.shape, (1, 3, 256, 512))
        self.assertEqual(ratio, 2.56)
        self.assertEqual(padding, (0, 0))
        self.assertEqual(tensor[0, 0, 0, 0], 1)
        self.assertEqual(tensor[0, 2, 0, 0], 0)

    def test_nms_is_class_aware_and_coordinates_are_restored(self):
        # Same box, two copies of class zero and one of class one.
        raw = np.array([[[50, 50, 50], [50, 50, 50], [40, 40, 40],
                         [40, 40, 40], [.9, .8, .1], [.1, .2, .85]]], dtype=np.float32)
        boxes = decode(raw, {0: 'A', 1: 'B'}, (100, 100, 3), 2, (10, 10), .25, .4)
        self.assertEqual([int(box.cls[0]) for box in boxes], [0, 1])
        np.testing.assert_allclose(boxes[0].xyxy[0], [10, 10, 30, 30])

    def test_empty_output_remains_inconclusive(self):
        raw = np.zeros((1, 6, 10), dtype=np.float32)
        self.assertEqual(decode(raw, {0: 'A', 1: 'B'}, (100, 100, 3), 1, (0, 0), .25, .4), [])
