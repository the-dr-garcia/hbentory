import os

# Point the server at a fake Product API host; respx intercepts every call to it.
os.environ["PRODUCT_API_URL"] = "http://products.test"
os.environ["PRODUCT_API_TIMEOUT_S"] = "2"
