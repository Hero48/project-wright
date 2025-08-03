#!/usr/bin/env python3
"""
ProjectWright Flask Application Runner
Simple script to start the Flask development server
"""

import os
from app import create_app

def main():
    """Run the Flask application"""
    # Create the Flask app
    app = create_app()

    # Get configuration from environment
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '1') == '1'

    print(f"🚀 Starting ProjectWright on http://localhost:{port}")
    print("Press Ctrl+C to stop")

    # Run the application
    app.run(
        host='0.0.0.0',
        port=port,
        debug=debug,
        threaded=True
    )

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n👋 Application stopped")
    except Exception as e:
        print(f"❌ Error: {e}")
