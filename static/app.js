// Renders the storefront product cards from the same SQLite catalog the MCP tools read.

const grid = document.getElementById('product-grid');

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function card(product) {
  const stockClass = product.in_stock ? 'stock' : 'stock out';
  const stockText = product.in_stock ? `${product.stock} in stock` : 'Out of stock';
  return `
    <article class="product-card">
      <div class="product-top">
        <span class="chip">${escapeHtml(product.category)}</span>
        <span class="${stockClass}">${escapeHtml(stockText)}</span>
      </div>
      <h3>${escapeHtml(product.name)}</h3>
      <p>${escapeHtml(product.description)}</p>
      <div class="product-price">${escapeHtml(product.price_display)} <small>/ ${escapeHtml(product.unit)}</small></div>
    </article>`;
}

async function loadProducts() {
  if (!grid) return;
  try {
    const response = await fetch('/api/products');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    const products = Array.isArray(data.products) ? data.products : [];
    grid.innerHTML = products.length
      ? products.map(card).join('')
      : '<p class="loading">The shelf is empty right now. Check back soon.</p>';
  } catch (error) {
    grid.innerHTML = '<p class="loading">Could not load the shelf. Refresh the page to try again.</p>';
    console.error('Failed to load products:', error);
  }
}

loadProducts();
