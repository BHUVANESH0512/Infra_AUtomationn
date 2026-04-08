import os

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'templates')

TYPE_TO_TEMPLATE = {
    "web_app":         "web_app.tf",
    "web_app_scaling": "web_app.tf",
    "linux_vm":        "vm.tf",
    "vm_with_lb":      "vm.tf",
    "static_site":     "web_app.tf",
    "secure_app":      "web_app.tf",
    "api_service":     "web_app.tf",
    "resource_group":  "resource_group.tf",
}

def generate_terraform(intent: dict) -> dict:
    infra_type = intent.get("type", "unknown")

    if infra_type == "unknown":
        return {
            "success": False,
            "error": "Sorry, this deployment type is not supported yet. Try: web app, Linux VM, static site, API service, or resource group."
        }

    template_file = TYPE_TO_TEMPLATE.get(infra_type)
    template_path = os.path.join(TEMPLATES_DIR, template_file)

    with open(template_path, "r") as f:
        terraform_code = f.read()

    return {
        "success": True,
        "type": infra_type,
        "terraform": terraform_code,
        "filename": f"{infra_type}.tf"
    }
