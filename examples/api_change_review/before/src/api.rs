pub struct ItemQuote {
    pub unit_price_cents: i32,
}

impl ItemQuote {
    pub fn total(&self, quantity: u32) -> i32 {
        self.unit_price_cents * quantity as i32
    }
}

pub fn get_item(item_id: &str) -> Option<&'static str> {
    if item_id == "item-1" {
        Some("sample item")
    } else {
        None
    }
}

pub fn legacy_total(prices: &[i32]) -> i32 {
    prices.iter().sum()
}
