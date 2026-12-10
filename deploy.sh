#!/bin/bash
set -e

echo "🚀 Deploying F&O Trading Bot..."

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python3 not found"
    exit 1
fi

# Check Node
if ! command -v node &> /dev/null; then
    echo "❌ Node not found"
    exit 1
fi

# Setup backend
echo "📦 Setting up backend..."
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cd ..

# Setup frontend
echo "📦 Setting up frontend..."
cd frontend
npm install
cd ..

# Create .env
if [ ! -f .env ]; then
    echo "⚙️ Creating .env file..."
    cp backend/.env.example .env
    echo "⚠️ Update .env with your Zerodha credentials"
fi

echo "✅ Deployment complete!"
echo "🎯 Next steps:"
echo "1. Update .env with your API keys"
echo "2. Run: python backend/app.py (Terminal 1)"
echo "3. Run: npm start --prefix frontend (Terminal 2)"
