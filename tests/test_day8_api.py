import unittest
from fastapi.testclient import TestClient
from backend.main import app


class TestDemoAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health(self):
        response = self.client.get('/health')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ok')

    def test_demo(self):
        response = self.client.get('/demo/reading')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['simulated'])

    def test_preview(self):
        response = self.client.post('/demo/reading', json={'temp_c': 27.5, 'ph': 7.2, 'turb_pct': 20})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['stored'])

    def test_invalid_ph(self):
        response = self.client.post('/demo/reading', json={'temp_c': 27.5, 'ph': 20, 'turb_pct': 20})
        self.assertEqual(response.status_code, 422)

    def test_openapi(self):
        self.assertIn('/demo/reading', self.client.get('/openapi.json').json()['paths'])


if __name__ == '__main__':
    unittest.main()
