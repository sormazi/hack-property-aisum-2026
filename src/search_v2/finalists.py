"""Request-local lazy verification; unverified alternatives remain retained."""


class FinalistQueue:
    def __init__(self):
        self.queues = {}
        self.attempted = {}

    @staticmethod
    def key(product):
        return (product["id"], product.get("image_url"), product.get("variant_id"))

    def take(self, scope, ranked, available):
        """One from a bounded cohort; drain the second before choosing a new cohort."""
        attempted = self.attempted.setdefault(scope, set())
        current = {self.key(p): p for p in available if self.key(p) not in attempted}
        queue = [key for key in self.queues.get(scope, []) if key in current]
        if not queue:
            queue = [self.key(p) for p in ranked if self.key(p) in current]
        if not queue:
            self.queues[scope] = []
            return [], False
        key = queue.pop(0)
        attempted.add(key)
        self.queues[scope] = queue
        return [current[key]], bool(queue)

    def clear(self):
        self.queues.clear()
        self.attempted.clear()
