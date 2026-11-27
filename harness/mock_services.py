"""No external services are required. This fixture supplies customer visit context."""
def customer_context(customer='test',visits=5):
    return {'customer':customer,'visits':visits}
