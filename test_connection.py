import os
import requests

API_BASE = os.environ.get("WA_GRAPH_API_BASE_URL", "https://graph.facebook.com")
API_VERSION = os.environ.get("WA_GRAPH_API_VERSION")
PHONE_NUMBER_ID = os.environ.get("WA_PHONE_NUMBER_ID")
ACCESS_TOKEN = os.environ.get("WA_ACCESS_TOKEN")


def main():
    if not API_VERSION or not PHONE_NUMBER_ID or not ACCESS_TOKEN:
        print("Missing env vars: WA_GRAPH_API_VERSION, WA_PHONE_NUMBER_ID, WA_ACCESS_TOKEN")
        return

    url = f"{API_BASE}/{API_VERSION}/{PHONE_NUMBER_ID}"
    headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}

    print(f"Checking connectivity to {url} ...")
    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        print("SUCCESS: Graph API reachable and token is valid for this phone number.")
    except requests.exceptions.RequestException as exc:
        print("FAILURE: Could not reach Graph API or token is invalid.")
        print(f"Error details: {exc}")


if __name__ == "__main__":
    main()
