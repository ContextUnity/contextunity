# GCP Cloud Run Template (Pulumi)

A generic, reusable Pulumi template to deploy a standard API + Frontend architecture on Google Cloud Run.

## Architecture
- **API Service**: Cloud Run service, private, connected to Serverless VPC Access.
- **Frontend Service**: Cloud Run service, public, can invoke API via IAM binding.
- **Database**: Connects via VPC connector.
- **Secrets**: Provisioned via Secret Manager.

## Usage
1. Set up Pulumi config `Pulumi.dev.yaml` based on `Pulumi.dev.yaml.example`.
2. Run `pulumi up`.
