pub fn score(items: &[u32]) -> u32 {
    items.iter().sum::<u32>() + 1
}
