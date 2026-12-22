use crate::pricing::score;

pub fn quote(items: &[u32]) -> u32 {
    score(items)
}
