"""Entry point for running locally without Docker."""
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

import uvicorn

if __name__ == '__main__':
    port = int(os.getenv('PORT', 8000))
    uvicorn.run('app.main:app', host='0.0.0.0', port=port, reload=True)
