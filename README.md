# ProjectWright - Academic Project Generator

A Flask-based SaaS application for generating academic projects following university guidelines, with integrated payment processing and AI-powered content generation.

## 🌟 Features

- **Academic Project Generation** - AI-powered content following university guidelines
- **Credit-Based System** - Pay-per-project with Paystack integration
- **Project Corrections** - Submit feedback and refine projects
- **User Management** - Complete authentication system
- **Word Export** - Download formatted Word documents
- **Responsive Design** - Modern UI with Tailwind CSS

## 🚀 Quick Start

### Prerequisites
- Python 3.8+
- Google Gemini API key
- Paystack API keys (optional for payments)

### Installation

1. **Clone and setup**
   ```bash
   git clone <repository-url>
   cd new
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Environment configuration**
   Create `.env` file:
   ```env
   SECRET_KEY=your-secret-key-here
   GEMINI_API_KEY=your-gemini-api-key
   PAYSTACK_PUBLIC_KEY=pk_test_your_key
   PAYSTACK_SECRET_KEY=sk_test_your_key
   ```

3. **Run application**
   ```bash
   python run.py
   ```

4. **Access at** `http://localhost:5000`

### Quick Start (Alternative)

For even easier setup, use the provided startup script:

```bash
git clone <repository-url>
cd new
chmod +x start.sh
./start.sh
```

The script will:
- Create virtual environment if needed
- Install dependencies automatically  
- Create `.env` template file
- Start the development server

**Note**: You'll still need to add your API keys to the `.env` file after first run.

## 📁 Project Structure

```
new/
├── app.py              # Main Flask application
├── database.py         # Database configuration
├── run.py             # Application runner
├── requirements.txt   # Dependencies
├── modules/
│   ├── auth/          # User authentication
│   ├── payments/      # Payment processing
│   └── projects/      # Project generation
├── templates/         # HTML templates
└── static/           # CSS/JS assets
```

## 🔧 Configuration

### Required API Keys

- **Google Gemini API**: Get from [Google AI Studio](https://makersuite.google.com/app/apikey)
- **Paystack API**: Get from [Paystack Dashboard](https://dashboard.paystack.com)

### Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `SECRET_KEY` | Flask secret key | Yes |
| `GEMINI_API_KEY` | Google Gemini API key | Yes |
| `PAYSTACK_PUBLIC_KEY` | Paystack public key | No |
| `PAYSTACK_SECRET_KEY` | Paystack secret key | No |

## 💳 Credit System

- 1 credit = 1 project generation
- Credits purchased via Paystack
- Supports cards, mobile money, bank transfers
- No expiration on credits

## 🚀 Deployment

### Production Setup
```bash
# Set production environment
export FLASK_ENV=production
export DATABASE_URL=postgresql://user:pass@host/db

# Run with Gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 "app:create_app()"
```

### Docker
```dockerfile
FROM python:3.9-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python", "run.py"]
```

## 🛠️ Development

### Database Models
- **User**: Authentication and profiles
- **Project**: Generated projects and chapters
- **Transaction**: Payment records
- **UserCredits**: Credit balance tracking

### Adding Features
1. Create new Blueprint in `modules/`
2. Register Blueprint in `app.py`
3. Add templates and routes
4. Update database models if needed

## 📞 Support

- **Issues**: Create GitHub issues for bugs/features
- **Documentation**: Check code comments and docstrings
- **Development**: Follow Flask best practices

## 📄 License

MIT License - see LICENSE file for details.

---

**Academic Project Generator for Ghanaian Universities**