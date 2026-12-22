pub struct ItemQuote {
    pub unit_price_cents: i64,
}

impl ItemQuote {
    pub fn total(&self, quantity: u32, discount_cents: i64) -> i64 {
        (self.unit_price_cents * quantity as i64 - discount_cents).max(0)
    }
}

pub fn get_item(item_id: &str, locale: &str) -> Option<String> {
    if item_id == "item-1" {
        Some(format!("sample item ({locale})"))
    } else {
        None
    }
}

pub fn estimate_tax(subtotal_cents: i64, rate: f64) -> i64 {
    (subtotal_cents as f64 * rate).round() as i64
}
