"""Start the SkyConnect prototype: python run.py  ->  http://127.0.0.1:5000"""
import os
import sys

from app import create_app
from app.db import init_db

app = create_app()

if __name__ == "__main__":
    if "--reset" in sys.argv:
        init_db(app.config["DATABASE"])
        print("Database rebuilt with fresh synthetic data.")
    port = int(os.environ.get("PORT", 5000))
    print(f"SkyConnect running on http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)
