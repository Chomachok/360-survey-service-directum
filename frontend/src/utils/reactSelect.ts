export const MIN_SEARCH_LENGTH = 3

export const filterAfterMinLength = (
  option: { label: string },
  inputValue: string,
): boolean => {
  const query = inputValue.trim().toLowerCase()
  if (query.length < MIN_SEARCH_LENGTH) return true
  return option.label.toLowerCase().includes(query)
}