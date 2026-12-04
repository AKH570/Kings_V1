(() => {
    const preview = document.getElementById('profit-per-share-preview');
    if (!preview) return;
    const distribution = document.getElementById(preview.dataset.distributionId);
    const shares = BigInt(preview.dataset.totalShares);
    function updatePreview() {
        const match = distribution.value.trim().match(/^(-?)(\d+)(?:\.(\d{0,2}))?$/);
        if (!match) {
            preview.value = '';
            return;
        }
        // Work in integer cents so half-up rounding also matches negative amounts.
        const cents = BigInt(match[2]) * 100n + BigInt((match[3] || '').padEnd(2, '0'));
        let result = cents / shares;
        if ((cents % shares) * 2n >= shares) result += 1n;
        const sign = match[1] && result !== 0n ? '-' : '';
        preview.value = sign + (result / 100n).toLocaleString('en-US') + '.'
            + (result % 100n).toString().padStart(2, '0');
    }
    distribution.addEventListener('input', updatePreview);
    updatePreview();
})();
