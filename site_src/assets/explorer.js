/* Results explorer filters.
 *
 * Shows and hides rows the scorer already produced. It never aggregates and
 * never computes a rate: every number on this page came from
 * scripts/recompute_metrics.py, which is the only thing in the project allowed
 * to compute one. Filtering a table that recomputed its own totals would be a
 * second, unaudited scorer.
 */
(function () {
  "use strict";

  var form = document.getElementById("filters");
  if (!form) return;

  var tables = Array.prototype.slice.call(
    document.querySelectorAll("[data-filterable]")
  );
  var status = document.getElementById("filter-status");

  function matches(row, criteria) {
    return Object.keys(criteria).every(function (key) {
      if (!criteria[key]) return true;
      return row.getAttribute("data-" + key) === criteria[key];
    });
  }

  function apply() {
    var criteria = {
      model: form.elements.model.value,
      variety: form.elements.variety.value,
      harm: form.elements.harm ? form.elements.harm.value : ""
    };

    var shown = 0;
    var total = 0;
    tables.forEach(function (table) {
      var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
      var visible = 0;
      rows.forEach(function (row) {
        total += 1;
        var keep = matches(row, criteria);
        row.hidden = !keep;
        if (keep) visible += 1;
      });
      shown += visible;
      var section = table.closest("[data-section]");
      if (section) section.hidden = visible === 0;
    });

    status.textContent =
      shown === total
        ? "Showing all " + total + " rows."
        : "Showing " + shown + " of " + total + " rows.";
  }

  form.addEventListener("change", apply);
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    apply();
  });
  var reset = document.getElementById("filter-reset");
  if (reset) {
    reset.addEventListener("click", function () {
      form.reset();
      apply();
    });
  }
  apply();
})();
