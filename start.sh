#!/bin/bash

# ProjectWright Development Startup Script
# Simple script to start the development server

set -e  # Exit on any error

echo "🎓 ProjectWright - Starting Development Server"
echo "=========================================="

# Check if virtual environment exists
if [ ! -d ".venv" ]; then
    echo "❌ Virtual environment not found!"
    echo "Please run: python -m venv .venv"
    exit 1
fi

# Activate virtual environment
echo "📦 Activating virtual environment..."
source .venv/bin/activate

# Check if requirements are installed
if ! python -c "import flask" 2>/dev/null; then
    echo "📥 Installing dependencies..."
    pip install -r requirements.txt
fi

# Check for .env file
if [ ! -f ".env" ]; then
    echo "⚠️  No .env file found. Creating template..."
    cat > .env << EOF
# Flask Configuration
SECRET_KEY=dev-secret-key-change-in-production
FLASK_ENV=development
FLASK_DEBUG=1

# API Keys (Add your keys here)
GEMINI_API_KEY=your-gemini-api-key-here
PAYSTACK_PUBLIC_KEY=pk_test_your-paystack-public-key
PAYSTACK_SECRET_KEY=sk_test_your-paystack-secret-key

# Database (Optional - defaults to SQLite)
# DATABASE_URL=sqlite:///site.db
EOF
    echo "📝 Created .env template. Please add your API keys."
    echo "   - Get Gemini API key from: https://makersuite.google.com/app/apikey"
    echo "   - Get Paystack keys from: https://dashboard.paystack.com"
    echo ""
fi

# Set development environment
export FLASK_ENV=development
export FLASK_DEBUG=1

echo "🚀 Starting Flask development server..."
echo "   URL: http://localhost:5000"
echo "   Press Ctrl+C to stop"
echo ""

# Start the application
python run.py
