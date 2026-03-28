# InfraSpeak 🚀
### The AI infrastructure platform developers trust and teams deploy with.
### Any cloud, one prompt. Automated, integrated and notified by default.

---

## ⚠️ Work In Progress

> 🐳 **Docker Integration** — Currently under development. 
> Docker automation features (Push to Azure, Health Check, 
> Clean Environment) are **not yet functional** in this release.
> Coming in the next version!

---

## 🎯 What Is InfraSpeak?

InfraSpeak is an AI-powered cloud infrastructure automation platform
that lets anyone — technical or not — deploy and manage cloud 
resources using plain English prompts.

No Terraform knowledge needed.
No DevOps expertise required.
Just describe what you want. We handle the rest.

**Before InfraSpeak:**


**After InfraSpeak:**


---

## ✨ Features

### ☁️ Azure Infrastructure Automation
- Generate production-ready Terraform files from plain English
- Auto deploy to Azure with live streaming logs
- Support for Node.js web apps, Linux VMs, 
  static websites, secure deployments, autoscaling apps
- Download generated .tf files for manual use
- Upload your own .tf files for deployment

### 📁 GitHub Integration
- Create and delete repositories instantly
- Rename and fork repositories
- Create, update and delete files
- Manage branches — create, delete, list, protect
- Handle pull requests — create, merge, close, list
- Track issues — create, close, reopen, comment
- Manage collaborators and releases
- All operations verified with Personal Access Token

### 💬 Slack Notifications
- Automatic notifications after every operation
- Rich Block Kit messages with operation details
- Real time deployment status updates
- Track every change — what deployed, 
  what failed, what was modified
- App URL delivered directly to your Slack channel
- Slack becomes your infrastructure news feed

### 🔐 Credential Verification
- Azure credentials verified before any deployment
- GitHub token verified before any repo operation
- Secure credential handling — never stored on server
- Credentials live in browser only

---

## 🏗️ Architecture

## 🏗️ Architecture
```
User Prompt (Plain English)
         ↓
Antigravity Frontend
         ↓
FastAPI Backend
         ↓
OpenRouter LLM (Claude 3.5 Sonnet)
Parses intent → extracts config
         ↓
Action Router
    ↙         ↓         ↘
Azure      GitHub      Slack
Handler    Handler     Handler
    ↓         ↓           ↓
classifier  REST API   Block Kit
    ↓                  Message
template_engine
    ↓
Terraform
init → plan → apply
    ↓
Azure Cloud Resources
    ↓
Slack Notification ✅
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Antigravity |
| Backend | Python + FastAPI |
| LLM | OpenRouter (Claude 3.5 Sonnet) |
| Infrastructure | Terraform + Azure |
| Version Control | GitHub REST API |
| Notifications | Slack API (Block Kit) |
| Environment | Python dotenv |
| HTTP Client | Requests |

---

## 📁 Project Structure
```
infra-speak/
├── backend/
│   ├── app.py                 # Main FastAPI application
│   ├── classifier.py          # Detects resource type from prompt
│   ├── template_engine.py     # Generates Terraform code
│   ├── requirements.txt       # Python dependencies
│   └── .env                   # Environment variables
├── templates/
│   ├── web_app.tf             # Node.js web app template
│   └── vm.tf                  # Linux VM template
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites
```bash
# Install Python
python --version  # 3.8+

# Install Terraform
https://developer.hashicorp.com/terraform/install

# Install Azure CLI
https://learn.microsoft.com/en-us/cli/azure/install-azure-cli
```

### Installation
```bash
# Clone the repository
git clone https://github.com/BHUVANESH0512/infra-speak
cd infra-speak

# Install dependencies
cd backend
pip install -r requirements.txt

# Setup environment variables
cp .env.example .env
# Fill in your credentials in .env
```

### Environment Variables
```bash
# .env file

# OpenRouter
OPENROUTER_API_KEY=your_openrouter_api_key

# Azure Service Principal
AZURE_CLIENT_ID=your_client_id
AZURE_CLIENT_SECRET=your_client_secret
AZURE_TENANT_ID=your_tenant_id
AZURE_SUBSCRIPTION_ID=your_subscription_id

# GitHub
GITHUB_TOKEN=your_personal_access_token
GITHUB_OWNER=your_github_username

# Slack
SLACK_BOT_TOKEN=xoxb-your-slack-bot-token
SLACK_CHANNEL=#deployments
```

### Run the Backend
```bash
cd backend
uvicorn app:app --reload --port 8000
```

---

## 📡 API Endpoints

### Azure
| Method | Endpoint | Description |
|---|---|---|
| POST | /verify-azure | Verify Azure credentials |
| POST | /generate | Generate Terraform from prompt |
| POST | /deploy | Deploy to Azure with live logs |



What Infra Automation does:
"Deploy a Node.js app on Azure"
→ Terraform generated in 5 seconds
→ Deployed to Azure in 2 minutes
→ Docker container pushed to cloud instantly
→ Slack notifies the team with live deployment status
→ Slack tracks every change — what is deployed, 
 what failed, what was deleted
→ Code saved to GitHub automatically

____docker is not working still in deployment don't use it------
