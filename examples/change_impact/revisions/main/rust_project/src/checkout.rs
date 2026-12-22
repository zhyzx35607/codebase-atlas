use crate::pricing::calculate_discount;

pub fn build_invoice(amount: i32) -> i32 {
    let discount = calculate_discount(amount);
    amount - discount
}

pub fn submit_invoice(amount: i32) -> i32 {
    build_invoice(amount)
}
