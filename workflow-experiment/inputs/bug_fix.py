"""A filter view and controllable transport. Completing a request calls back immediately."""


class Transport:
    def __init__(self):
        self.pending = {}
        self.sequence = 0

    def send(self, key, callback):
        self.sequence += 1
        self.pending[self.sequence] = (key, callback)
        return self.sequence

    def resolve(self, request_id, data):
        _, callback = self.pending.pop(request_id)
        callback(data, None)

    def reject(self, request_id, reason):
        _, callback = self.pending.pop(request_id)
        callback(None, reason)


class FilterView:
    def __init__(self, transport):
        self.transport = transport
        self.key = None
        self.items = []
        self.error = None
        self.loading = False
        self.active = None

    def select(self, key):
        self.key = key
        self.loading = True
        self.error = None

        def completed(data, error):
            if error is None:
                self.items = data
            if self.active != request_id:
                return
            self.error = error
            self.loading = False

        request_id = self.transport.send(key, completed)
        self.active = request_id
        return request_id

    def retry(self):
        return self.select(self.key)
