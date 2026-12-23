(function () {
    var KEY = "bluelineAdmin";
    var path = window.location.pathname;
    var onAdmin = path === "/admin" || path.indexOf("/admin/") === 0;
    var onLogin = path.indexOf("/admin/login") === 0;

    function isBackForward() {
        var nav = performance.getEntriesByType("navigation")[0];
        return !!(nav && nav.type === "back_forward");
    }

    function leaveAdmin() {
        document.documentElement.style.visibility = "hidden";
        window.location.replace("/");
    }

    window.addEventListener("pageshow", function (event) {
        if (!onAdmin || onLogin) {
            return;
        }
        if ((event.persisted || isBackForward()) && sessionStorage.getItem(KEY) !== "1") {
            leaveAdmin();
        }
    });

    if (!onAdmin || onLogin) {
        return;
    }

    sessionStorage.setItem(KEY, "1");

    document.addEventListener("DOMContentLoaded", function () {
        var nav = document.querySelector(".navbar-nav.ms-auto");
        if (!nav || document.getElementById("blueline-logout")) {
            return;
        }
        var item = document.createElement("li");
        item.className = "nav-item d-flex align-items-center";
        item.innerHTML = '<button type="button" class="btn btn-sm btn-danger" id="blueline-logout">Выйти</button>';
        nav.insertBefore(item, nav.firstChild);
        item.querySelector("button").addEventListener("click", function () {
            sessionStorage.setItem(KEY, "0");
            var form = document.getElementById("logout-form");
            if (form) {
                form.submit();
                return;
            }
            window.location.href = "/admin/logout/";
        });
    });
})();
