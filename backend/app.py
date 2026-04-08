import subprocess
import tempfile
import os
import json
import base64
import time
import shutil
import requests as http_requests

from flask import Flask, request, jsonify, Response, stream_with_context, render_template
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
    admin_password = azure_config.get("admin_password", "Azure@IaC2024!")

    def run_deploy():
        work_dir = tempfile.mkdtemp()
        try:
            with open(os.path.join(work_dir, "main.tf"), "w") as f: f.write(terraform_code)
            env = os.environ.copy()
            env["ARM_CLIENT_ID"]       = azure_config.get("client_id", "")
            env["ARM_CLIENT_SECRET"]   = azure_config.get("client_secret", "")
            env["ARM_TENANT_ID"]       = azure_config.get("tenant_id", "")
            env["ARM_SUBSCRIPTION_ID"] = azure_config.get("subscription_id", "")
            env["TF_VAR_admin_password"] = admin_password  # pass password via env — no prompt

            steps = [
                ("terraform init",  ["terraform", "init",  "-no-color", "-input=false"]),
                ("terraform plan",  ["terraform", "plan",  "-no-color", "-input=false"]),
                ("terraform apply", ["terraform", "apply", "-no-color", "-input=false", "-auto-approve"])
            ]
            for name, cmd in steps:
                yield f"data: \n\n data: ── {name} ──────────────────\n\n"
                proc = subprocess.Popen(cmd, cwd=work_dir, env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, bufsize=1)
                for line in proc.stdout:
                    yield f"data: {line.rstrip()}\n\n"
                proc.wait()
                if proc.returncode != 0:
                    err_msg = f"{name} failed (exit code {proc.returncode})"
                    yield f"data: ERROR:{err_msg}\n\n"
                    notify_slack(app_name, "N/A", "failure",
                                 f"🔴 Deployment FAILED at step: {name}")
                    return

            url = f"https://{app_name}.azurewebsites.net"
            github_url = save_to_github(terraform_code, app_name)
            ts = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
            yield f"data: DONE:{url}\n\n"
            yield f"data: ✅ Deployment complete! App URL: {url}\n\n"
            if github_url:
                yield f"data: 📁 Terraform config saved to GitHub: {github_url}\n\n"
            # ✅ Notify Slack on success
            notify_slack(
                app_name, url, "success",
                f"✅ Infrastructure deployed successfully at {ts}\n"
                f"App URL: {url}" + (f"\nGitHub: {github_url}" if github_url else "")
            )
        except Exception as e:
            yield f"data: ERROR:{str(e)}\n\n"
            notify_slack(app_name, "N/A", "failure", f"🔴 Deployment exception: {str(e)}")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    return Response(stream_with_context(run_deploy()), mimetype="text/event-stream")


# ---------------------------------------------------------------------------
# Frontend Template
# ---------------------------------------------------------------------------



@app.route("/")
def index():
    return render_template("index.html")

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
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", debug=False, port=port)
