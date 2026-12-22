mod pricing;

use crate::pricing::score_items;

fn main() {
    println!("{}", score_items(&[12, 8, 5]));
}
