mod discount;
use crate::discount::apply_discount;

pub fn rust_total(unit_price: i32, quantity: i32) -> i32 {
    subtotal(unit_price * quantity)
}

fn subtotal(value: i32) -> i32 {
    value
}

pub fn rust_total_after_discount(unit_price: i32, quantity: i32) -> i32 {
    let total = unit_price * quantity;
    apply_discount(total)
}
