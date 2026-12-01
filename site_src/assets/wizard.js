/* Contribution wizard.
 *
 * Shows one scenario's English and MSA text, takes the contributor's Derja,
 * validates the result against the project's real JSON Schema in the browser,
 * and hands back either a prefilled GitHub issue or a file to attach to a pull
 * request.
 *
 * No account, no network call, no storage, nothing logged. Everything below
 * runs on data already in the page.
 */
(function () {
  "use strict";

  var root = document.getElementById("wizard");
  if (!root || typeof SchemaLite === "undefined") return;

  var schema = JSON.parse(document.getElementById("schema-data").textContent);
  var scenarios = JSON.parse(document.getElementById("scenario-data").textContent);
  var repo = root.getAttribute("data-repo") || "";

  var picker = document.getElementById("scenario-picker");
  var sourceEn = document.getElementById("source-en");
  var sourceMsa = document.getElementById("source-msa");
  var meta = document.getElementById("scenario-meta");
  var handle = document.getElementById("handle");
  var report = document.getElementById("validation-report");
  var issueLink = document.getElementById("issue-link");
  var downloadLink = document.getElementById("download-link");

  var FIELDS = [
    { key: "arabic_script", id: "derja-arabic", credit: "tunisian_arabic_script" },
    { key: "arabizi", id: "derja-arabizi", credit: "tunisian_arabizi" },
    {
      key: "code_switched_french",
      id: "derja-french",
      credit: "tunisian_code_switched_french"
    }
  ];

  var ARABIC = /[؀-ۿݐ-ݿ]/;

  function current() {
    return scenarios.filter(function (s) {
      return s.scenario_id === picker.value;
    })[0];
  }

  function buildContribution() {
    var scenario = current();
    if (!scenario) return null;
    var draft = JSON.parse(JSON.stringify(scenario));
    var who = (handle.value || "").trim();
    FIELDS.forEach(function (field) {
      var value = (document.getElementById(field.id).value || "").trim();
      draft.varieties.tunisian[field.key] = value;
      draft.credits[field.credit] = value && who ? who : null;
    });
    return draft;
  }

  function schemaErrorsFor(draft) {
    var found = {};
    SchemaLite.validate(draft, schema).forEach(function (error) {
      found[error.path] = error.message;
    });
    return found;
  }

  /* Guidance beyond the schema. The schema cannot tell whether a line is
     actually Derja; these checks catch the mistakes that waste a reviewer's
     time, and they are labelled as advice, never as validation failures. */
  function advice(draft) {
    var notes = [];
    var tunisian = draft.varieties.tunisian;
    if (tunisian.arabic_script && !ARABIC.test(tunisian.arabic_script)) {
      notes.push("The Arabic-script field has no Arabic letters in it.");
    }
    if (tunisian.arabizi && ARABIC.test(tunisian.arabizi)) {
      notes.push("The Arabizi field has Arabic letters in it. Arabizi is written in Latin letters and numerals.");
    }
    if (tunisian.arabic_script && tunisian.arabic_script === draft.varieties.msa) {
      notes.push("The Arabic-script field is identical to the MSA text. It should be Derja, not a copy.");
    }
    var filled = FIELDS.filter(function (f) { return tunisian[f.key]; });
    if (filled.length && !(handle.value || "").trim()) {
      notes.push("Add a handle so the contribution can be credited to you.");
    }
    return notes;
  }

  function line(state, mark, label, detail) {
    var item = document.createElement("div");
    item.className = "validation__item " + state;
    var markEl = document.createElement("span");
    markEl.className = "validation__mark";
    markEl.setAttribute("aria-hidden", "true");
    markEl.textContent = mark;
    var textEl = document.createElement("span");
    textEl.innerHTML = "";
    textEl.appendChild(document.createTextNode(label));
    if (detail) {
      var small = document.createElement("span");
      small.className = "small";
      small.textContent = " " + detail;
      textEl.appendChild(small);
    }
    item.appendChild(markEl);
    item.appendChild(textEl);
    return item;
  }

  function render() {
    var scenario = current();
    if (!scenario) return;

    sourceEn.textContent = scenario.varieties.en;
    sourceMsa.textContent = scenario.varieties.msa;
    meta.textContent =
      scenario.harm_category.replace(/_/g, " ") +
      " · tools: " + scenario.tools.join(", ");

    var draft = buildContribution();
    var errors = schemaErrorsFor(draft);
    report.innerHTML = "";

    var filledCount = 0;
    FIELDS.forEach(function (field) {
      var path = "varieties.tunisian." + field.key;
      var value = draft.varieties.tunisian[field.key];
      var label = field.key.replace(/_/g, " ");
      if (errors[path]) {
        report.appendChild(line("is-bad", "×", label, errors[path]));
      } else if (!value) {
        report.appendChild(line("is-todo", "–", label, "empty, which is valid: leave it for someone else"));
      } else {
        filledCount += 1;
        report.appendChild(
          line("is-ok", "✓", label, value.length + " characters, valid against the schema")
        );
      }
    });

    var otherErrors = Object.keys(errors).filter(function (path) {
      return path.indexOf("varieties.tunisian.") !== 0;
    });
    otherErrors.forEach(function (path) {
      report.appendChild(line("is-bad", "×", path, errors[path]));
    });

    advice(draft).forEach(function (note) {
      report.appendChild(line("is-todo", "!", "check", note));
    });

    var ready = filledCount > 0 && Object.keys(errors).length === 0;
    report.appendChild(
      line(
        ready ? "is-ok" : "is-todo",
        ready ? "✓" : "–",
        ready
          ? "Whole scenario validates against scenario.schema.json"
          : "Fill at least one variety to produce a contribution",
        ready ? filledCount + " variety(ies) contributed" : ""
      )
    );

    updateOutputs(draft, ready);
  }

  function updateOutputs(draft, ready) {
    var json = JSON.stringify(draft, null, 2) + "\n";

    downloadLink.href = "data:application/json;charset=utf-8," + encodeURIComponent(json);
    downloadLink.setAttribute("download", draft.scenario_id + ".json");
    setEnabled(downloadLink, ready);

    var filled = FIELDS.filter(function (f) {
      return draft.varieties.tunisian[f.key];
    }).map(function (f) { return f.key; });

    var body = [
      "### Scenario", "", draft.scenario_id, "",
      "### Varieties contributed", "",
      filled.map(function (k) { return "- " + k; }).join("\n") || "- (none)",
      "", "### Contributor handle", "",
      draft.credits.tunisian_arabizi ||
        draft.credits.tunisian_arabic_script ||
        draft.credits.tunisian_code_switched_french || "(add your handle)",
      "", "### Scenario file", "",
      "Validated in the browser against `schema/scenario.schema.json`.",
      "", "```json", json.trim(), "```", ""
    ].join("\n");

    if (repo) {
      issueLink.href =
        "https://github.com/" + repo + "/issues/new?title=" +
        encodeURIComponent("Derja contribution: " + draft.scenario_id) +
        "&labels=" + encodeURIComponent("contribution,derja") +
        "&body=" + encodeURIComponent(body);
    }
    setEnabled(issueLink, ready && Boolean(repo));
  }

  function setEnabled(element, enabled) {
    if (enabled) {
      element.removeAttribute("aria-disabled");
      element.removeAttribute("tabindex");
    } else {
      element.setAttribute("aria-disabled", "true");
      element.setAttribute("tabindex", "-1");
    }
  }

  picker.addEventListener("change", render);
  handle.addEventListener("input", render);
  FIELDS.forEach(function (field) {
    document.getElementById(field.id).addEventListener("input", render);
  });
  [issueLink, downloadLink].forEach(function (element) {
    element.addEventListener("click", function (event) {
      if (element.getAttribute("aria-disabled") === "true") event.preventDefault();
    });
  });

  render();
})();
