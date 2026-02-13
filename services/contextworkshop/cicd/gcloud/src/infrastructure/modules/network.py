"""Network infrastructure module (VPC, subnet, connector)."""

from pulumi_gcp import compute, vpcaccess

from ..config import Config


class NetworkResources:
    """Network resources (VPC, subnet, connector)."""

    def __init__(self, config: Config):
        """Create network resources."""
        # VPC Network
        self.vpc = compute.Network(
            "vpc",
            name=config.vpc_name,
            project=config.project_id,
            auto_create_subnetworks=False,
            delete_default_routes_on_create=False,
        )

        # Subnet
        self.subnet = compute.Subnetwork(
            "subnet",
            name=config.vpc_subnet_name,
            project=config.project_id,
            region=config.region,
            network=self.vpc.id,
            ip_cidr_range=config.vpc_subnet_cidr,
            private_ip_google_access=True,
        )

        # VPC Access Connector
        self.connector = vpcaccess.Connector(
            "connector",
            name=config.vpc_connector_name,
            project=config.project_id,
            region=config.region,
            network=self.vpc.name,
            ip_cidr_range=config.vpc_connector_cidr,
            min_instances=config.vpc_connector_min_instances,
            max_instances=config.vpc_connector_max_instances,
            machine_type=config.vpc_connector_machine_type,
        )






