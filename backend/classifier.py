from openai import OpenAI
from dotenv import load_dotenv
import json
import os

load_dotenv()

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY"),
)


SUPPORTED_TYPES = ["web_app", "web_app_scaling", "linux_vm", "vm_with_lb", "static_site", "secure_app", "api_service", "resource_group"]

SYSTEM_PROMPT = """
You are a strict Azure infrastructure intent classifier for an IaC generator tool.

Your ONLY job is to read the user's request and return a single valid JSON object.
Do NOT explain anything. Do NOT use markdown. Do NOT wrap in code fences.
Return RAW JSON only — the very first character must be '{' and the last must be '}'.

== OUTPUT SCHEMA ==
{
  "type": "<one of the supported types below>",
  "scaling": true or false,
  "secure": true or false,
  "runtime": "nodejs" | "python" | "dotnet" | null
}

== SUPPORTED TYPES & WHEN TO USE THEM ==
- web_app        → any web app, REST API, backend on Azure App Service (no autoscaling)
- web_app_scaling → web app + autoscale / scale out / high traffic / multiple instances
- linux_vm       → virtual machine, VM, SSH access, compute instance, server
- vm_with_lb     → VM + load balancer, multiple VMs, traffic distribution
- static_site    → static website, HTML/CSS/JS only, no backend, blob storage site
- secure_app     → HTTPS only, SSL, TLS, firewall rules, restricted access, secure deployment
- api_service    → dedicated API gateway or microservice endpoint on App Service
- resource_group → Azure resource group, RG, container for resources, create resource group

== FIELD RULES ==
- scaling: set true ONLY if user mentions autoscale, scaling, scale out, high traffic, or multiple instances
- secure: set true if user mentions HTTPS, SSL, TLS, firewall, secure, or restricted
- runtime: "nodejs" if Node/JavaScript/TypeScript; "python" if Python/Django/FastAPI/Flask; "dotnet" if .NET/C#; null for VMs or unknown

== FALLBACK ==
If the request does not match ANY supported type, return exactly:
{"type": "unknown"}

== EXAMPLES ==
User: "Deploy a Node.js web app"          → {"type": "web_app", "scaling": false, "secure": false, "runtime": "nodejs"}
User: "VM with load balancer"             → {"type": "vm_with_lb", "scaling": false, "secure": false, "runtime": null}
User: "Secure Python API with autoscale" → {"type": "web_app_scaling", "scaling": true, "secure": true, "runtime": "python"}
User: "Static HTML website"              → {"type": "static_site", "scaling": false, "secure": false, "runtime": null}
User: "Create a resource group"          → {"type": "resource_group", "scaling": false, "secure": false, "runtime": null}
User: "I want a new Azure RG"            → {"type": "resource_group", "scaling": false, "secure": false, "runtime": null}
"""

def classify_intent(user_prompt: str) -> dict:
    response = client.chat.completions.create(
        model="anthropic/claude-3.5-haiku",
        max_tokens=200,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]
    )

    raw = response.choices[0].message.content.strip()

    try:
        intent = json.loads(raw)
        return intent
    except json.JSONDecodeError:
        return {"type": "unknown"}
