from opentelemetry import metrics

meter = metrics.get_meter("ddf.singleflight")

calls = meter.create_counter("ddf.singleflight.calls")

duration = meter.create_histogram("ddf.singleflight.duration", unit="s")

size = meter.create_histogram("ddf.singleflight.result.size", unit="By")

reconnects = meter.create_counter("ddf.singleflight.pubsub.reconnects")

failures = meter.create_counter("ddf.singleflight.failures")
