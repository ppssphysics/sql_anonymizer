// Copy-to-clipboard for buttons with data-copy="<textarea id>".
document.addEventListener("click", function (ev) {
  var btn = ev.target.closest("[data-copy]");
  if (!btn) return;
  var el = document.getElementById(btn.getAttribute("data-copy"));
  if (!el) return;
  var label = btn.textContent;
  var done = function () {
    btn.textContent = "Copied";
    setTimeout(function () { btn.textContent = label; }, 1500);
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(el.value).then(done);
  } else {
    el.select();
    document.execCommand("copy");
    done();
  }
});

// Show an uploaded script in its textarea as soon as the file is chosen.
// This is only a preview: the server decodes the file itself (UTF-16 / cp1252 detection)
// and shows the decoded text after submit.
document.addEventListener("change", function (ev) {
  var input = ev.target;
  if (!input.matches || !input.matches("input[type=file][data-load-into]")) return;
  var target = document.getElementById(input.getAttribute("data-load-into"));
  var file = input.files && input.files[0];
  if (!target || !file) return;
  var reader = new FileReader();
  reader.onload = function () { target.value = reader.result; };
  reader.readAsText(file); // honours a UTF-8 / UTF-16 byte-order mark
});
