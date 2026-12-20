// Finance windows (templates/finance_transaction_view.html, finance_account_view.html).
// A transaction's Type shows or hides the transfer and tag rows; a transfer between two currencies shows "Arrives as".
// An account's Type shows Goal for savings and Credit limit for credit cards.
(function () {
  function value(form, name) {
    const field = form.querySelector('[name="' + name + '"]:checked') || form.querySelector('input[name="' + name + '"]');
    return field ? field.value : "";
  }

  function syncTransfer(form) {
    const grid = form.querySelector(".finance-txn-grid");
    if (!grid) return;
    let currencies = {};
    try { currencies = JSON.parse(grid.dataset.currencies || "{}"); } catch (err) { currencies = {}; }
    const from = currencies[value(form, "account_uid")];
    const to = currencies[value(form, "to_account_uid")];
    grid.toggleAttribute("data-two-currencies", !!(from && to && from !== to));
  }

  function sync(form) {
    if (form.id === "finance-transaction-form") {
      const grid = form.querySelector(".finance-txn-grid");
      if (grid) grid.dataset.txnType = value(form, "type");
      syncTransfer(form);
    } else if (form.id === "finance-account-form") {
      const grid = form.querySelector(".finance-account-grid");
      if (grid) grid.dataset.acctType = value(form, "type");
    }
  }

  document.addEventListener("change", function (e) {
    const form = e.target && e.target.form;
    if (!form || (form.id !== "finance-transaction-form" && form.id !== "finance-account-form")) return;
    sync(form);
  });
  // A window that opens already filled in (a transfer started from an account) shows the right rows at once.
  document.addEventListener("cc-modal-content", function () {
    document.querySelectorAll("#finance-transaction-form, #finance-account-form").forEach(sync);
  });
})();
