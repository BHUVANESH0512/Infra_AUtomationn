FROM python:3.11-slim

# Install system dependencies and Terraform
RUN apt-get update && apt-get install -y \
    wget \
    unzip \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Download and Install Terraform
RUN wget https://releases.hashicorp.com/terraform/1.8.0/terraform_1.8.0_linux_amd64.zip \
    && unzip terraform_1.8.0_linux_amd64.zip \
    && mv terraform /usr/local/bin/ \
    && rm terraform_1.8.0_linux_amd64.zip

# Set working directory
WORKDIR /app

# Copy requirement and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY . .

# Expose port and run Gunicorn
EXPOSE 5000
CMD ["gunicorn", "app:app", "--bind", "0.0.0.0:5000", "--workers", "1", "--timeout", "120"]
