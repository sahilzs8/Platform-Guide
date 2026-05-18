#!/bin/bash

# OmniZen Streamlit Application Launcher

echo "🤖 Starting OmniZen Streamlit Interface..."
echo ""

# Check if .env exists
if [ ! -f .env ]; then
    echo "⚠️  No .env file found. Creating from .env.example..."
    cp .env.example .env
    echo "✅ .env file created. Please edit it with your backend API URL if needed."
    echo ""
fi

# Check if backend is running
echo "🔍 Checking backend connectivity..."
BACKEND_URL=$(grep API_BASE_URL .env | cut -d '=' -f2)
if [ -z "$BACKEND_URL" ]; then
    BACKEND_URL="http://localhost:8000"
fi

curl -s "${BACKEND_URL}/ping" > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "✅ Backend is running at ${BACKEND_URL}"
else
    echo "⚠️  Cannot connect to backend at ${BACKEND_URL}"
    echo "   Make sure your FastAPI backend is running!"
fi
echo ""

# Start Streamlit
echo "🚀 Launching Streamlit application..."
echo "   Access at: http://localhost:8501"
echo ""

streamlit run app.py
