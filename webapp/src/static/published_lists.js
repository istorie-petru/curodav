// Published Lists page interactions: copy-to-clipboard, form validation

(function () {
    // Copy to clipboard functionality
    function initCopyButtons() {
        document.querySelectorAll('.copy-link-btn').forEach(function (btn) {
            btn.addEventListener('click', function () {
                var url = this.getAttribute('data-url');
                if (!url) return;

                navigator.clipboard.writeText(url).then(function () {
                    showCopyFeedback(btn);
                }).catch(function () {
                    fallbackCopy(url, btn);
                });
            });
        });
    }

    function showCopyFeedback(btn) {
        var originalHTML = btn.innerHTML;
        btn.innerHTML = '<svg class="icon icon-sm" aria-hidden="true"><use href="#icon-check-square"></use></svg>';
        btn.classList.add('copied');
        btn.setAttribute('aria-label', t("Copied!"));
        btn.title = t("Copied!");

        setTimeout(function () {
            btn.innerHTML = originalHTML;
            btn.classList.remove('copied');
            btn.setAttribute('aria-label', t("Copy link"));
            btn.title = t("Copy link");
        }, 2000);
    }

    function fallbackCopy(text, btn) {
        var textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        try {
            document.execCommand('copy');
            showCopyFeedback(btn);
        } catch (e) {
            window.ccToast({ message: 'Could not copy link', variant: 'error' });
        }
        document.body.removeChild(textarea);
    }

    // Truncate long URLs in table with tooltip on hover
    function initUrlTruncation() {
        document.querySelectorAll('.truncated-url').forEach(function (el) {
            var fullUrl = el.getAttribute('data-full-url');
            if (fullUrl && fullUrl.length > 45) {
                el.title = fullUrl;
            }
        });
    }

    // Initialize on DOM ready
    document.addEventListener('DOMContentLoaded', function () {
        initCopyButtons();
        initUrlTruncation();
    });
})();