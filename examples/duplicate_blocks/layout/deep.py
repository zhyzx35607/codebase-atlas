class Summary:
    def calculate(self, items):
        subtotal = 0
        for item in items:
            subtotal += item["price"]
            subtotal += item["tax"]
        return round(subtotal, 2)
