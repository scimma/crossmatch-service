from django.core.management.base import BaseCommand
from brokers.fink.consumer import BROKER_NAME, consume_alerts
from core.metrics import start_metrics_server, zero_ingest_series


class Command(BaseCommand):
    help = "Run Fink alert ingest"

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('Starting Fink alert ingest...'))
        zero_ingest_series(BROKER_NAME)
        start_metrics_server()
        consume_alerts()
