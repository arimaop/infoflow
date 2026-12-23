(function () {
    // Личная страница, восстановленная кнопкой «Назад» из памяти браузера, перезагружается с сервера
    window.addEventListener("pageshow", function (event) {
        if (event.persisted && document.body.hasAttribute("data-private")) {
            window.location.reload();
        }
    });

    function copyText(text) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(text);
        }
        var area = document.createElement("textarea");
        area.value = text;
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        area.remove();
        return Promise.resolve();
    }

    // Кнопки «Скопировать» и «Написать во ВКонтакте»
    document.querySelectorAll("[data-copy]").forEach(function (el) {
        el.addEventListener("click", function () {
            var source = document.getElementById(el.getAttribute("data-copy"));
            var done = document.getElementById("copy-done");
            copyText(source.value).then(function () {
                if (done) { done.hidden = false; }
            });
        });
    });

    // Уведомление о cookie
    var banner = document.getElementById("cookie");
    try {
        if (banner && !localStorage.getItem("cookie-ok")) { banner.hidden = false; }
        var ok = document.getElementById("cookie-ok");
        if (ok) {
            ok.addEventListener("click", function () {
                localStorage.setItem("cookie-ok", "1");
                banner.hidden = true;
            });
        }
    } catch (error) { /* localStorage недоступен */ }
})();
