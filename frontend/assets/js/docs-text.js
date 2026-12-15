export function renderDocsText(node, text) {
  const parts = text.split(/(\*\*[^*\n]+\*\*|(?<![\p{L}\p{N}_])_[^_\n]+_(?![\p{L}\p{N}_])|\n)/u);
  node.replaceChildren(...parts.map((part, index) => {
    if (index % 2 === 0) return document.createTextNode(part);
    if (part === '\n') return document.createElement('br');
    const marker = part.startsWith('**') ? 2 : 1;
    const formatted = document.createElement(marker === 2 ? 'strong' : 'em');
    formatted.textContent = part.slice(marker, -marker);
    return formatted;
  }));
}
