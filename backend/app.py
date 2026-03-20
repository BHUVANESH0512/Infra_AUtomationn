import subprocess
import tempfile
import os
import json
import base64
import time
import shutil
import requests as http_requests

from flask import Flask, request, jsonify, Response, stream_with_context
from flask_cors import CORS
from dotenv import load_dotenv
from classifier import classify_intent
from template_engine import generate_terraform

load_dotenv(override=True)
app = Flask(__name__)
CORS(app)

# ---------------------------------------------------------------------------
# GitHub & Slack Helpers
# ---------------------------------------------------------------------------

def save_to_github(terraform_code: str, app_name: str) -> str:
    token = os.getenv("GITHUB_TOKEN", "")
    owner = os.getenv("GITHUB_OWNER", "")
    repo  = "infra-configs"
    path  = f"deployments/{app_name}/main.tf"
    if not token or not owner or token.startswith("your_"): return ""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
    sha = None
    try:
        resp = http_requests.get(api_url, headers=headers, timeout=5)
        if resp.status_code == 200: sha = resp.json().get("sha")
    except: pass
    encoded = base64.b64encode(terraform_code.encode()).decode()
    payload = {"message": f"feat: config for {app_name}", "content": encoded}
    if sha: payload["sha"] = sha
    try:
        resp = http_requests.put(api_url, headers=headers, json=payload, timeout=10)
        return resp.json().get("content", {}).get("html_url", "")
    except: return ""

def notify_slack(app_name: str, app_url: str, status: str, description: str):
    token = os.getenv("SLACK_BOT_TOKEN", "")
    if not token or token.startswith("xoxb-your"): return
    emoji = "✅" if status == "success" else "❌"
    ts = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": f"{emoji} {status.upper()}: {app_name}"}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Event:*\n{description}"},
            {"type": "mrkdwn", "text": f"*Time:*\n{ts}"}
        ]}
    ]
    if app_url and app_url != "N/A":
        blocks.append({"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "🌐 Open Link"}, "url": app_url, "style": "primary"}]})
    try:
        http_requests.post("https://slack.com/api/chat.postMessage", headers={"Authorization": f"Bearer {token}"}, json={"channel": "#deployments", "blocks": blocks}, timeout=5)
    except: pass

@app.route("/notify-slack", methods=["POST"])
def slack_notif():
    data = request.get_json()
    notify_slack(data.get("app_name"), data.get("app_url"), data.get("status"), data.get("description"))
    return jsonify({"success": True})

# ---------------------------------------------------------------------------
# GitHub Unified API
# ---------------------------------------------------------------------------

@app.route("/github-api", methods=["POST"])
def github_api():
    data = request.get_json()
    action = data.get("action")
    token = data.get("token") or os.getenv("GITHUB_TOKEN")
    owner = data.get("owner") or os.getenv("GITHUB_OWNER")
    
    if not token:
        return jsonify({"success": False, "error": "Missing GitHub token"})
        
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    
    # If owner isn't provided or we want to ensure we operate on the authenticated user:
    if not owner or owner == "":
        try:
            resp = http_requests.get("https://api.github.com/user", headers=headers)
            if resp.status_code == 200:
                owner = resp.json().get("login")
            else:
                return jsonify({"success": False, "error": "Invalid token or could not fetch user profile"})
        except Exception as e:
            return jsonify({"success": False, "error": "Failed to authenticate token"})

    try:
        if action == "verify":
            resp = http_requests.get("https://api.github.com/user", headers=headers)
            print(f"[GH-API] verify -> {resp.status_code}")
            if resp.status_code == 200: return jsonify({"success": True, "login": resp.json().get("login")})
            return jsonify({"success": False, "error": "Invalid token"})
            
        elif action == "create":
            repo_name = data.get("repo_name")
            print(f"[GH-API] create -> https://api.github.com/user/repos (name: {repo_name})")
            resp = http_requests.post("https://api.github.com/user/repos", headers=headers, json={"name": repo_name, "private": False})
            print(f"[GH-API] create resp -> {resp.status_code}")
            if resp.status_code == 201: return jsonify({"success": True, "repo_url": resp.json().get("html_url")})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        elif action == "delete":
            repo_name = data.get("repo_name")
            url = f"https://api.github.com/repos/{owner}/{repo_name}"
            print(f"[GH-API] delete -> URL: {url}")
            resp = http_requests.delete(url, headers=headers)
            print(f"[GH-API] delete resp -> {resp.status_code} - {resp.text}")
            if resp.status_code == 204: return jsonify({"success": True})
            return jsonify({"success": False, "error": resp.json().get("message", "Failed to delete")})
            
        elif action == "rename":
            old_name = data.get("old_name")
            new_name = data.get("new_name")
            url = f"https://api.github.com/repos/{owner}/{old_name}"
            print(f"[GH-API] rename -> URL: {url} to {new_name}")
            resp = http_requests.patch(url, headers=headers, json={"name": new_name})
            print(f"[GH-API] rename resp -> {resp.status_code} - {resp.text}")
            if resp.status_code == 200: return jsonify({"success": True, "repo_url": resp.json().get("html_url")})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        elif action == "fork":
            target_repo = data.get("target_repo") # owner/repo
            resp = http_requests.post(f"https://api.github.com/repos/{target_repo}/forks", headers=headers)
            if resp.status_code == 202: return jsonify({"success": True, "repo_url": resp.json().get("html_url")})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        elif action == "info":
            repo_name = data.get("repo_name")
            resp = http_requests.get(f"https://api.github.com/repos/{owner}/{repo_name}", headers=headers)
            if resp.status_code == 200: 
                d = resp.json()
                info = f"Description: {d.get('description')}\nStars: {d.get('stargazers_count')}\nLanguage: {d.get('language')}\nVisibility: {d.get('visibility')}\nURL: {d.get('html_url')}"
                return jsonify({"success": True, "info": info})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        elif action == "list":
            resp = http_requests.get("https://api.github.com/user/repos?sort=updated&per_page=15", headers=headers)
            if resp.status_code == 200:
                repos = [r.get("full_name") for r in resp.json()]
                return jsonify({"success": True, "repos": repos})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        elif action == "visibility":
            repo_name = data.get("repo_name")
            private = data.get("private")
            resp = http_requests.patch(f"https://api.github.com/repos/{owner}/{repo_name}", headers=headers, json={"private": private})
            if resp.status_code == 200: return jsonify({"success": True})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        elif action == "archive":
            repo_name = data.get("repo_name")
            resp = http_requests.patch(f"https://api.github.com/repos/{owner}/{repo_name}", headers=headers, json={"archived": True})
            if resp.status_code == 200: return jsonify({"success": True})
            return jsonify({"success": False, "error": resp.json().get("message")})
            
        return jsonify({"success": False, "error": "Unknown action"})
    except Exception as e: 
        print(f"[GH-API] Exception: {e}")
        return jsonify({"success": False, "error": str(e)})


# ---------------------------------------------------------------------------
# Deploy Flow (SSE)
# ---------------------------------------------------------------------------

@app.route("/deploy", methods=["POST"])
def deploy():
    data = request.get_json()
    terraform_code = data.get("terraform_code")
    app_name = data.get("app_name", "web-app")
    azure_config = data.get("azure_config", {})

    def run_deploy():
        work_dir = tempfile.mkdtemp()
        try:
            with open(os.path.join(work_dir, "main.tf"), "w") as f: f.write(terraform_code)
            env = os.environ.copy()
            env["ARM_CLIENT_ID"] = azure_config.get("client_id", "")
            env["ARM_CLIENT_SECRET"] = azure_config.get("client_secret", "")
            env["ARM_TENANT_ID"] = azure_config.get("tenant_id", "")
            env["ARM_SUBSCRIPTION_ID"] = azure_config.get("subscription_id", "")
            env["PATH"] = f"D:\\terraform_bin;{env.get('PATH', '')}"
            
            steps = [
                ("terraform init", ["terraform", "init", "-no-color"]),
                ("terraform plan", ["terraform", "plan", "-no-color"]),
                ("terraform apply", ["terraform", "apply", "-auto-approve", "-no-color"])
            ]
            for name, cmd in steps:
                yield f"data: \\n\\n data: ── {name} ──────────────────\\n\\n"
                proc = subprocess.Popen(cmd, cwd=work_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                for line in proc.stdout: yield f"data: {line.rstrip()}\\n\\n"
                proc.wait()
                if proc.returncode != 0:
                    yield f"data: ERROR:{name} failed\\n\\n"
                    return

            url = f"https://{app_name}.azurewebsites.net"
            github_url = save_to_github(terraform_code, app_name)
            yield f"data: DONE:{url}\\n\\n"
        except Exception as e: yield f"data: ERROR:{str(e)}\\n\\n"
        finally: shutil.rmtree(work_dir, ignore_errors=True)

    return Response(stream_with_context(run_deploy()), mimetype="text/event-stream")

# ---------------------------------------------------------------------------
# Frontend Template
# ---------------------------------------------------------------------------

INDEX_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Azure IaC Generator</title>
    <script src="https://unpkg.com/@lottiefiles/dotlottie-wc@0.9.3/dist/dotlottie-wc.js" type="module"></script>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: system-ui, sans-serif; background: #0a0a0a; color: #e8e8e8; padding: 40px 20px; display: flex; flex-direction: column; align-items: center; min-height: 100vh; }
        h1 { font-size: 28px; margin-bottom: 8px; }
        .sub { color: #666; font-size: 14px; margin-bottom: 30px; }
        .card { width: 100%; max-width: 800px; background: #141414; border: 1px solid #222; border-radius: 16px; padding: 24px; margin-bottom: 16px; }
        
        .entrance-container { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 20px; width: 100%; max-width: 900px; margin-top: 20px; }
        .choice-card { background: #111; border: 1px solid #222; border-radius: 16px; padding: 40px 20px; text-align: center; cursor: pointer; transition: all .2s; }
        .choice-card:hover { transform: translateY(-5px); border-color: #3b82f6; background: #161616; }
        .choice-icon { font-size: 48px; margin-bottom: 12px; }
        
        .config-header { display: flex; justify-content: space-between; cursor: pointer; padding: 5px 0; }
        .config-body { display: none; padding-top: 20px; }
        .config-body.open { display: block; }
        .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom:15px;}
        label { display: block; font-size: 11px; color: #777; margin-bottom: 4px; text-transform: uppercase; }
        input, textarea, select { width: 100%; background: #080808; border: 1px solid #222; border-radius: 8px; color: #fff; padding: 10px; outline: none; transition: border-color .2s; }
        input:focus, textarea:focus, select:focus { border-color: #3b82f6; }
        
        button { background: #2563eb; color: #fff; border: none; border-radius: 8px; padding: 10px 20px; cursor: pointer; font-weight: 600; transition: background .2s; }
        button:hover { background: #1d4ed8; }
        button:disabled { opacity: 0.5; }
        
        .back-btn { background: transparent; border: 1px solid #333; color: #888; margin-bottom: 20px; padding: 5px 12px; font-size: 12px; }
        .back-btn:hover { background: #222; color: #fff; }

        .examples { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 15px; }
        .chip { background: #1a1a1a; border: 1px solid #222; padding: 5px 12px; border-radius: 20px; font-size: 12px; cursor: pointer; color: #888; }
        .chip:hover { border-color: #444; color: #eee; }

        #output { display: none; margin-top: 20px; }
        pre, .api-output { background: #050505; border: 1px solid #222; padding: 15px; border-radius: 10px; color: #4ade80; font-family: monospace; overflow-x: auto; max-height: 400px; white-space: pre-wrap;}
        .btn-row { display: flex; gap: 10px; margin-top: 15px; align-items: center; }

        .modal-overlay { display: none; position: fixed; inset: 0; background: rgba(0,0,0,.8); backdrop-filter: blur(4px); z-index: 1000; align-items: center; justify-content: center; }
        .modal-overlay.open { display: flex; }
        .log-modal { background: #111; border: 1px solid #222; border-radius: 12px; width: 90%; max-width: 800px; padding: 20px; max-height: 80vh; overflow-y: auto; }
        .repo-modal { background: #111; border: 1px solid #222; border-radius: 12px; width: 90%; max-width: 400px; padding: 25px;}
        .spinner { display: inline-block; width: 14px; height: 14px; border: 2px solid rgba(255,255,255,0.2); border-top-color: #fff; border-radius: 50%; animation: spin 0.8s linear infinite; margin-right: 8px; }
        @keyframes spin { to { transform: rotate(360deg); } }
        @keyframes blink { 0% { opacity: 1; } 50% { opacity: 0; } 100% { opacity: 1; } }

        #azure-flow, #github-flow { display: none; width: 100%; max-width: 800px; }
        .badge-verified { background: #14532d; color: #4ade80; padding: 4px 10px; border-radius: 10px; font-size: 11px; display: none; margin-left: 10px; }
        .badge-verified.show { display: inline-block; }
        
        .gh-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 15px; margin-top: 20px;}
        .gh-btn { background: #1a1a1a; border: 1px solid #333; color: #ddd; padding: 15px; text-align: left; }
        .gh-btn:hover { background: #222; border-color: #555;}
        
        .gh-actions-container { display: none;}
        .gh-actions-container.show { display: block;}
        
        .slack-btn { position: fixed; left: 20px; bottom: 20px; width: 44px; height: 44px; background: #111; border: 1px solid #333; border-radius: 50%; display: flex; align-items: center; justify-content: center; cursor: pointer; box-shadow: 0 4px 12px rgba(0,0,0,0.5); transition: all 0.2s; z-index: 1000; }
        .slack-btn:hover { transform: scale(1.1) translateY(-2px); background: #1a1a1a; border-color: #555; }
        .slack-btn img { width: 22px; height: 22px; }
    </style>
</head>
<body>
    <a href="https://app.slack.com/client/T0AM7JC0WBW/C0AMAS20ZM2" target="_blank" class="slack-btn" title="Open Slack Logs">
        <img src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/slack/slack-original.svg" alt="Slack">
    </a>
    
    <dotlottie-wc src="https://lottie.host/6fc6c195-b8a9-45ba-9879-2d7569dec0ec/VbyVyzM7LS.lottie" style="width: 100%; max-width: 900px; height: 350px; margin-bottom: 20px;" autoplay loop></dotlottie-wc>

    <!-- Selection Screen -->
    <div id="main-entrance" class="entrance-container">
        <div class="choice-card" onclick="switchFlow('azure')">
            <img src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/azure/azure-original.svg" alt="Azure" class="choice-icon" style="width:64px; height:64px; margin: 0 auto 12px; display: block;">
            <h3>Azure Cloud</h3>
            <p>Generate, edit, deploy Terraforms</p>
        </div>
        <div class="choice-card" onclick="switchFlow('github')">
            <img src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/github/github-original.svg" alt="GitHub" class="choice-icon" style="width:64px; height:64px; filter: invert(1); margin: 0 auto 12px; display: block;">
            <h3>GitHub Management</h3>
            <p>8-Op Repository Hub</p>
        </div>
        <div class="choice-card" onclick="switchFlow('docker')">
            <img src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/docker/docker-original.svg" alt="Docker" class="choice-icon" style="width:64px; height:64px; margin: 0 auto 12px; display: block;">
            <h3>Docker</h3>
            <p>Container Management</p>
        </div>
    </div>

    <!-- Azure Flow -->
    <div id="azure-flow">
        <button class="back-btn" onclick="switchFlow('main')">← Back to Menu</button>
        <div class="card">
            <div class="config-header" onclick="document.getElementById('azure-config-body').classList.toggle('open')">
                <span>⚙️ Azure Credentials <span id="azure-badge" class="badge-verified">✓ Verified</span></span>
                <span>▼</span>
            </div>
            <div id="azure-config-body" class="config-body">
                <div class="grid-2">
                    <div><label>Client ID</label><input type="text" id="az-cid"></div>
                    <div><label>Client Secret</label><input type="password" id="az-sec"></div>
                    <div><label>Tenant ID</label><input type="text" id="az-tid"></div>
                    <div><label>Subscription ID</label><input type="text" id="az-sub"></div>
                </div>
                <button onclick="saveAzCreds()">💾 Save for Session</button>
            </div>
        </div>
        <div class="card">
            <textarea id="prompt" rows="3" placeholder="Describe your infra..."></textarea>
            <div class="btn-row">
                <button id="gen-btn" onclick="generate()">⚡ Generate</button>
                <button onclick="document.getElementById('upload-input').click()" style="background:#333;">📂 Upload .tf</button>
                <input type="file" id="upload-input" hidden accept=".tf" onchange="handleUpload(event)">
                <span id="gen-status"></span>
            </div>
            <div class="examples">
                <div class="chip" style="background:#1e293b; color:#f8fafc; border-color:#334155;" onclick="setPrompt('Node.js web app')">Node.js web app</div>
                <div class="chip" onclick="setPrompt('Linux VM with open ports')">Linux VM with open ports</div>
                <div class="chip" onclick="setPrompt('Secure web app deployment')">Secure web app deployment</div>
                <div class="chip" onclick="setPrompt('Static website on Azure')">Static website on Azure</div>
                <div class="chip" onclick="setPrompt('Web app with autoscaling')">Web app with autoscaling</div>
                <div class="chip" onclick="setPrompt('API service on Azure')">API service on Azure</div>
            </div>
        </div>
        <div id="output">
            <pre id="code"></pre>
            <div class="btn-row">
                <button onclick="downloadTf()" style="background:#14532d;">⬇️ Download .tf file</button>
                <button id="deploy-btn" onclick="deployAz()" style="background:#16a34a;">☁️ Deploy to Azure</button>
                <span id="slack-azure" style="display:none; color:#4ade80; font-size:12px;">💬 Slack Notified</span>
            </div>
        </div>
    </div>

    <!-- GitHub Flow -->
    <div id="github-flow">
        <button class="back-btn" onclick="switchFlow('main')">← Back to Menu</button>
        <div class="card">
            <div class="config-header" onclick="document.getElementById('gh-config-body').classList.toggle('open')">
                <span>🛡️ GitHub Credentials <span id="gh-badge" class="badge-verified">✓ Verified</span></span>
                <span>▼</span>
            </div>
            <div id="gh-config-body" class="config-body open">
                <div class="grid-2">
                    <div><label>GitHub Owner / Username</label><input type="text" id="gh-owner" placeholder="e.g. valid-user"></div>
                    <div><label>Personal Access Token</label><input type="password" id="gh-token" placeholder="ghp_..."></div>
                </div>
                <button id="gh-verify-btn" onclick="verifyGhCreds()">Check & Verify</button>
            </div>
        </div>

        <div id="gh-actions-area" class="card">
            <h3>Repository Operations</h3>
            <p style="color:#666; font-size:12px; margin-bottom:10px;">Select an API action to perform. Slack logs automatically.</p>
            <div id="gh-output-area" style="display:none;">
                <div class="api-output" id="gh-output-text"></div>
            </div>
            <div class="gh-grid">
                <button class="gh-btn" onclick="openGhModal('create')">➕ Create Repository</button>
                <button class="gh-btn" onclick="openGhModal('delete')" style="color:#f87171;">🗑️ Delete Repository</button>
                <button class="gh-btn" onclick="openGhModal('rename')">✏️ Rename Repository</button>
                <button class="gh-btn" onclick="openGhModal('fork')">🍴 Fork Repository</button>
                <button class="gh-btn" onclick="openGhModal('info')">📋 Get Repo Details</button>
                <button class="gh-btn" onclick="doGhAction('list')">📂 List My Repos</button>
                <button class="gh-btn" onclick="openGhModal('visibility')">👁️ Change Visibility</button>
                <button class="gh-btn" onclick="openGhModal('archive')">📦 Archive Repository</button>
            </div>
            <div id="slack-gh" style="margin-top:20px; display:none; color:#4ade80; font-size:12px;">💬 Slack Notified</div>
        </div>
    </div>

    <!-- Docker Flow -->
    <div id="docker-flow" style="display:none; width: 100%; max-width: 800px;">
        <button class="back-btn" onclick="switchFlow('main')">← Back to Menu</button>
        
        <!-- SECTION 1: Credentials -->
        <div class="card">
            <div class="config-header" onclick="document.getElementById('docker-config-body').classList.toggle('open')">
                <span>🐳 Docker Credentials <span id="docker-badge" class="badge-verified">✓ Docker Connected</span></span>
                <span>▼</span>
            </div>
            <div id="docker-config-body" class="config-body open">
                <div class="grid-2">
                    <div><label>Docker Host</label><input type="text" id="dock-host" value="localhost:2375"></div>
                    <div><label>Docker Username</label><input type="text" id="dock-user" placeholder="Docker Hub username"></div>
                    <div><label>Docker Password</label><input type="password" id="dock-pass" placeholder="Password or PAT"></div>
                </div>
                <button onclick="verifyDockerCreds(event)">Check & Verify</button>
            </div>
        </div>

        <!-- SECTION 2: Operations -->
        <div class="card">
            <textarea id="dock-prompt" rows="3" placeholder="Describe what you want to do with Docker..."></textarea>
            <div class="btn-row">
                <button id="dock-exec-btn" onclick="execDocker(event)">⚡ Execute</button>
                <button id="dock-comp-btn" onclick="composeDocker(event)" style="background:#555;">📋 Compose</button>
            </div>
            <div class="examples">
                <div class="chip" style="background:#1e293b; color:#f8fafc; border-color:#334155;" onclick="setDockPrompt('Run PostgreSQL')">Run PostgreSQL</div>
                <div class="chip" onclick="setDockPrompt('Run MongoDB')">Run MongoDB</div>
                <div class="chip" onclick="setDockPrompt('Run Redis')">Run Redis</div>
                <div class="chip" onclick="setDockPrompt('Run Node.js app')">Run Node.js app</div>
                <div class="chip" onclick="setDockPrompt('Monitor containers')">Monitor containers</div>
                <div class="chip" onclick="setDockPrompt('Cleanup Docker')">Cleanup Docker</div>
            </div>
        </div>

        <!-- SECTION 3: Container Actions -->
        <div class="card">
            <h3>Container Actions</h3>
            <p style="color:#666; font-size:12px; margin-bottom:10px;">Select an action to perform on your containers.</p>
            <div class="gh-grid">
                <button class="gh-btn" onclick="dockAction(event, 'push_azure')" style="color:#60a5fa;">🚀 Push to Azure</button>
                <button class="gh-btn" onclick="dockAction(event, 'health')" style="color:#4ade80;">🔍 Health Check</button>
                <button class="gh-btn" onclick="dockAction(event, 'clean')" style="color:#f87171;">🧹 Clean Environment</button>
            </div>
        </div>

        <!-- SECTION 4: Live Output -->
        <div id="docker-output-area" class="card" style="display:block;">
            <h3 style="display:flex; align-items:center;">
                Container Logs <span style="display:inline-block; width:8px; height:8px; background:#22c55e; border-radius:50%; margin-left:8px; animation:blink 1.5s infinite;"></span>
            </h3>
            <pre id="dock-output" style="background:#000; border:1px solid #333; padding:15px; border-radius:8px; color:#a3e635; font-family:monospace; margin-top:10px; min-height:150px;">Logs will appear here...</pre>
        </div>
    </div>

    <!-- Azure Modals -->
    <div id="modal" class="modal-overlay">
        <div class="log-modal">
            <div style="display:flex; justify-content:space-between; margin-bottom:15px;">
                <h3 id="modal-title">Logs</h3>
                <button onclick="document.getElementById('modal').classList.remove('open')" style="padding:4px 10px; background:#222;">✕</button>
            </div>
            <pre id="log-output" style="color:#aaa; font-size:12px; min-height:200px; white-space:pre-wrap;"></pre>
            <div id="deploy-success" style="display:none; margin-top:15px; gap:15px; align-items:center;">
                <span style="color:#4ade80; font-weight:bold;">✅ Success!</span>
                <a id="app-link" href="#" target="_blank" style="color:#60a5fa; text-decoration:none;">🌐 Open Application</a>
            </div>
        </div>
    </div>

    <!-- GitHub Universal Modal -->
    <div id="gh-univ-modal" class="modal-overlay">
        <div class="repo-modal">
            <h3 id="gh-modal-title" style="margin-bottom:15px;"></h3>
            <div id="gh-modal-inputs"></div>
            <div class="btn-row" style="margin-top:25px;">
                <button id="gh-modal-submit">Submit</button>
                <button onclick="document.getElementById('gh-univ-modal').classList.remove('open')" style="background:#222;">Cancel</button>
            </div>
        </div>
    </div>

    <script>
        let lastCode = "";
        let lastFile = "main.tf";
        let azureCfg = {};
        let ghCfg = {};
        let activeGhAction = "";

        // UI Flow
        function setPrompt(text) {
            document.getElementById('prompt').value = text;
        }

        function switchFlow(flow) {
            ["main-entrance", "azure-flow", "github-flow", "docker-flow"].forEach(id => document.getElementById(id).style.display = "none");
            if(flow === 'main') document.getElementById('main-entrance').style.display = 'grid';
            else document.getElementById(flow + '-flow').style.display = 'block';
        }

        // Docker Stubs for UI/UX Demo
        function setDockPrompt(text) { document.getElementById('dock-prompt').value = text; }
        
        function verifyDockerCreds(e) { 
            const btn = e.target; 
            const origText = btn.textContent;
            btn.innerHTML = '<span class="spinner"></span>Verifying...'; 
            btn.disabled = true;
            setTimeout(() => {
                document.getElementById('docker-badge').classList.add('show');
                document.getElementById('docker-config-body').classList.remove('open');
                btn.textContent = origText; 
                btn.disabled = false;
            }, 800);
        }

        function execDocker(e) {
            const btn = e.target; const orig = btn.innerHTML;
            btn.innerHTML = '<span class="spinner"></span>Executing...'; btn.disabled = true;
            setTimeout(() => { document.getElementById('dock-output').textContent += "\\n> Executing command... Done.\\n"; btn.innerHTML = orig; btn.disabled = false; }, 800);
        }

        function composeDocker(e) {
            const btn = e.target; const orig = btn.innerHTML;
            btn.innerHTML = '<span class="spinner"></span>Composing...'; btn.disabled = true;
            setTimeout(() => { document.getElementById('dock-output').textContent += "\\n> Composing services... Done.\\n"; btn.innerHTML = orig; btn.disabled = false; }, 800);
        }

        function dockAction(e, actionName) {
            const btn = e.target; const orig = btn.innerHTML;
            btn.innerHTML = '<span class="spinner"></span>Processing...'; btn.disabled = true;
            setTimeout(() => { document.getElementById('dock-output').textContent += "\\n> Action '" + actionName + "' completed successfully.\\n"; btn.innerHTML = orig; btn.disabled = false; }, 800);
        }

        // Azure Stuff
        function saveAzCreds() {
            azureCfg = {
                client_id: document.getElementById('az-cid').value.trim(),
                client_secret: document.getElementById('az-sec').value.trim(),
                tenant_id: document.getElementById('az-tid').value.trim(),
                subscription_id: document.getElementById('az-sub').value.trim()
            };
            if(!azureCfg.client_id) return alert("Fill fields.");
            document.getElementById('azure-badge').classList.add('show');
            document.getElementById('azure-config-body').classList.remove('open');
            alert("Azure credentials saved.");
        }

        async function generate() {
            const p = document.getElementById('prompt').value.trim();
            if(!p) return;
            const btn = document.getElementById('gen-btn');
            btn.disabled = true;
            document.getElementById('gen-status').innerHTML = '<span class="spinner"></span>';
            try {
                const r = await fetch('/generate', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({prompt:p}) });
                const d = await r.json();
                if(d.success) {
                    lastCode = d.terraform;
                    lastFile = d.filename;
                    document.getElementById('code').textContent = d.terraform;
                    document.getElementById('output').style.display = 'block';
                } else alert(d.error);
            } catch(e) { alert("Server error"); }
            finally { 
                btn.disabled = false; 
                document.getElementById('gen-status').innerHTML = '';
            }
        }

        function handleUpload(e) {
            const f = e.target.files[0];
            const r = new FileReader();
            r.onload = (v) => {
                lastCode = v.target.result;
                lastFile = f.name;
                document.getElementById('code').textContent = lastCode;
                document.getElementById('output').style.display = 'block';
            };
            r.readAsText(f);
        }

        function downloadTf() {
            const a = document.createElement('a');
            a.href = URL.createObjectURL(new Blob([lastCode], {type:'text/plain'}));
            a.download = lastFile;
            a.click();
        }

        async function deployAz() {
            if(!azureCfg.client_id) return alert("Configure credentials first!");
            document.getElementById('modal').classList.add('open');
            const out = document.getElementById('log-output');
            out.textContent = "🚀 Initiating deployment...\\n";
            try {
                const res = await fetch('/deploy', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({terraform_code:lastCode, app_name:lastFile.replace('.tf',''), azure_config:azureCfg}) });
                const reader = res.body.getReader();
                const dec = new TextDecoder();
                let isOk = false, appUrl = "";
                while(true) {
                    const {done, value} = await reader.read();
                    if(done) break;
                    dec.decode(value).split('\\n').forEach(l => {
                        if(!l.includes('data: ')) return;
                        const m = l.replace('data: ', '').trim();
                        if(m.startsWith('DONE:')) { isOk = true; appUrl = m.slice(5); }
                        else if(m.startsWith('ERROR:')) { out.textContent += "❌ " + m.slice(6) + "\\n"; }
                        else if(m) { out.textContent += m + "\\n"; }
                        out.scrollTop = out.scrollHeight;
                    });
                }
                if(isOk) {
                    document.getElementById('deploy-success').style.display = 'flex';
                    document.getElementById('app-link').href = appUrl;
                    slackNotif(lastFile.replace('.tf',''), appUrl, 'success', 'Deployed Azure infra', 'azure');
                }
            } catch(e) { out.textContent += "❌ Error\\n"; }
        }

        // Slack
        async function slackNotif(name, url, stat, desc, sec) {
            const el = document.getElementById('slack-' + sec);
            try {
                await fetch('/notify-slack', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({app_name:name, app_url:url, status:stat, description:desc}) });
                el.style.display = 'inline';
                setTimeout(() => el.style.display='none', 4000);
            } catch(e) {}
        }

        // GitHub verified flow
        async function verifyGhCreds() {
            ghCfg.owner = document.getElementById('gh-owner').value.trim();
            ghCfg.token = document.getElementById('gh-token').value.trim();
            const btn = document.getElementById('gh-verify-btn');
            btn.textContent = "Verifying...";
            btn.disabled = true;
            try {
                const r = await fetch('/github-api', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({action:'verify', ...ghCfg})});
                const d = await r.json();
                if(d.success) {
                    // Auto-fix the owner name with the exact login returned from GitHub to prevent 404s
                    ghCfg.owner = d.login;
                    document.getElementById('gh-owner').value = d.login;
                    
                    document.getElementById('gh-badge').classList.add('show');
                    document.getElementById('gh-config-body').classList.remove('open');
                    document.getElementById('gh-actions-area').classList.add('show');
                } else alert("Invalid GitHub Credentials.");
            } catch(err) { alert("Server error."); }
            finally {
                btn.textContent = "Check & Verify";
                btn.disabled = false;
            }
        }

        function openGhModal(action) {
            activeGhAction = action;
            const title = document.getElementById('gh-modal-title');
            const inputs = document.getElementById('gh-modal-inputs');
            inputs.innerHTML = "";
            let html = "";
            
            if(action === 'create') {
                title.textContent = "Create Repository";
                html = `<label>Repository Name</label><input type="text" id="m-name">`;
            } else if(action === 'delete') {
                title.textContent = "Delete Repository";
                html = `<label>Repository Name (Action is Permanent)</label><input type="text" id="m-name">`;
            } else if(action === 'rename') {
                title.textContent = "Rename Repository";
                html = `<label>Current Name</label><input type="text" id="m-old" style="margin-bottom:10px;"><label>New Name</label><input type="text" id="m-new">`;
            } else if(action === 'fork') {
                title.textContent = "Fork Repository";
                html = `<label>Target Repo (owner/repo)</label><input type="text" id="m-name" placeholder="octocat/Hello-World">`;
            } else if(action === 'info') {
                title.textContent = "Get Repository Details";
                html = `<label>Repository Name</label><input type="text" id="m-name">`;
            } else if(action === 'visibility') {
                title.textContent = "Change Visibility";
                html = `<label>Repository Name</label><input type="text" id="m-name" style="margin-bottom:10px;">
                        <label>Visibility</label>
                        <select id="m-priv"><option value="true">Private</option><option value="false">Public</option></select>`;
            } else if(action === 'archive') {
                title.textContent = "Archive Repository";
                html = `<label>Repository Name (Action is read-only)</label><input type="text" id="m-name">`;
            }
            
            inputs.innerHTML = html;
            document.getElementById('gh-modal-submit').onclick = () => doGhAction(action);
            document.getElementById('gh-univ-modal').classList.add('open');
        }

        async function doGhAction(action) {
            let payload = { action, ...ghCfg };
            let repoName = "";

            if(action !== 'list') {
                if(action === 'rename') {
                    payload.old_name = document.getElementById('m-old').value.trim();
                    payload.new_name = document.getElementById('m-new').value.trim();
                    repoName = payload.new_name;
                } else if(action === 'visibility') {
                    payload.repo_name = document.getElementById('m-name').value.trim();
                    payload.private = document.getElementById('m-priv').value === "true";
                    repoName = payload.repo_name;
                } else if(action === 'fork') {
                    payload.target_repo = document.getElementById('m-name').value.trim();
                    repoName = payload.target_repo.split('/')[1] || "forked-repo";
                } else {
                    payload.repo_name = document.getElementById('m-name')?.value.trim();
                    repoName = payload.repo_name;
                }
            } else repoName = "User-Repos";

            document.getElementById('gh-univ-modal').classList.remove('open');
            const outArea = document.getElementById('gh-output-area');
            const outTxt = document.getElementById('gh-output-text');
            outArea.style.display = 'block';
            outTxt.textContent = `Processing ${action}...`;

            try {
                const res = await fetch('/github-api', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
                const d = await res.json();
                
                if(d.success) {
                    if(action === 'list') { outTxt.textContent = "--- Repositories ---\\n" + d.repos.join('\\n'); }
                    else if(action === 'info') { outTxt.textContent = "--- Details ---\\n" + d.info; }
                    else { outTxt.textContent = `✅ Successfully completed: ${action}`; }

                    let url = d.repo_url || "N/A";
                    slackNotif(repoName || "GitHub Repo", url, "success", `Performed ${action} operation`, 'gh');
                } else {
                    outTxt.textContent = `❌ Failed: ${d.error}`;
                    slackNotif(repoName || "GitHub Repo", "N/A", "failed", `Failed ${action} operation\\n*Reason:* ${d.error || 'Unknown error'}`, 'gh');
                }
            } catch(e) { outTxt.textContent = "❌ Network Error"; }
        }
    </script>
</body>
</html>
"""

@app.route("/")
def index():
    return INDEX_HTML

@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json()
    prompt = data.get("prompt", "").strip()
    if not prompt: return jsonify({"success": False, "error": "Prompt is empty."})
    try:
        intent = classify_intent(prompt)
        result = generate_terraform(intent)
        return jsonify(result)
    except Exception as e: return jsonify({"success": False, "error": str(e)})

if __name__ == "__main__":
    app.run(debug=True, port=5000)
