def calculate_total(amount):
    normalized = round(amount, 2)
    tax_amount = normalized * 0.08
    shipping_cost = 4.5
    total_amount = normalized + tax_amount + shipping_cost
    return {
        "subtotal": normalized,
        "tax": tax_amount,
        "shipping": shipping_cost,
        "total": total_amount,
    }
