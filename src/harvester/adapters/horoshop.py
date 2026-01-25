import requests
import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class HoroshopClient:
    """
    Adapter for Horoshop API v1.
    Handles authentication and data extraction.
    """

    def __init__(self, domain: str, login: str, password: str = None):
        self.base_url = f"https://{domain}/api"
        self.login = login
        self.password = password
        self.token: Optional[str] = None

    def authenticate(self) -> bool:
        """Obtain API Token."""
        url = f"{self.base_url}/auth/login"
        payload = {"login": self.login, "password": self.password}
        try:
            resp = requests.post(url, json=payload)
            resp.raise_for_status()
            self.token = resp.json().get("token")
            return True
        except Exception as e:
            logger.error(f"Horoshop Auth Failed: {e}")
            return False

    def get_catalog(self, page: int = 1) -> Dict:
        """Fetch list of products from catalog."""
        url = f"{self.base_url}/catalog/export"
        headers = {"Authorization": f"Bearer {self.token}"}
        params = {"page": page}
        resp = requests.get(url, headers=headers, params=params)
        resp.raise_for_status()
        return resp.json()

    def get_product_details(self, product_id: int) -> Dict:
        """Fetch detailed attributes for a single product."""
        url = f"{self.base_url}/catalog/product"
        headers = {"Authorization": f"Bearer {self.token}"}
        params = {"id": product_id}
        resp = requests.get(url, headers=headers, params=params)
        resp.raise_for_status()
        return resp.json()
