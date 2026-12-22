// Test BAT-12: destaca la pregunta activa y desliza hasta la siguiente al responder.
// Sin este script el formulario se ve entero y funciona igual.
(function () {
    const form = document.getElementById('test-form');
    const tarjetas = [...form.querySelectorAll('.question-card')];
    const enviar = form.querySelector('.btn-test');
    const suave = matchMedia('(prefers-reduced-motion: no-preference)').matches;
    let conFlechas = false;  // con las flechas solo se elige; la página no salta
    let conEnter = false;
    let espera;

    const respondida = (t) => t.querySelector('input:checked') !== null;

    function activar(tarjeta) {
        tarjetas.forEach((t) => t.classList.toggle('activa', t === tarjeta));
    }

    function ir(destino) {
        activar(destino);
        destino.scrollIntoView({ behavior: suave ? 'smooth' : 'auto', block: 'center' });
    }

    function progreso() {
        const n = tarjetas.filter(respondida).length;
        tarjetas.forEach((t) => t.classList.toggle('answered', respondida(t)));
        document.getElementById('respondidas').textContent = n;
        form.querySelector('[role=progressbar]').setAttribute('aria-valuenow', n);
        form.querySelector('.progress-fill').style.width = (n / tarjetas.length * 100) + '%';
    }

    // Siguiente sin responder después de `desde` (o antes, si quedó alguna); si no, el botón de envío.
    function avanzar(desde, conFoco) {
        const i = tarjetas.indexOf(desde);
        const orden = tarjetas.slice(i + 1).concat(tarjetas.slice(0, i));
        const destino = orden.find((t) => !respondida(t));
        ir(destino || enviar);
        if (conFoco) (destino ? destino.querySelector('input') : enviar).focus({ preventScroll: true });
    }

    form.addEventListener('change', (e) => {
        progreso();
        const tarjeta = e.target.closest('.question-card');
        activar(tarjeta);
        clearTimeout(espera);
        const conFoco = conEnter;
        conEnter = false;
        if (!conFlechas) espera = setTimeout(() => avanzar(tarjeta, conFoco), 280);
    });

    form.addEventListener('keydown', (e) => {
        conFlechas = e.key.startsWith('Arrow');
        if (e.key === 'Enter' && e.target.type === 'radio') {
            e.preventDefault();  // Enter confirma y avanza en vez de enviar a medias
            e.target.checked = true;
            conEnter = true;
            e.target.dispatchEvent(new Event('change', { bubbles: true }));
        }
    });

    form.addEventListener('pointerdown', () => { conFlechas = false; });
    form.addEventListener('focusin', (e) => {
        const tarjeta = e.target.closest('.question-card');
        if (tarjeta) activar(tarjeta);
    });

    form.addEventListener('submit', () => { enviar.disabled = true; });

    form.classList.add('js');
    progreso();
    const pendiente = tarjetas.find((t) => !respondida(t));
    activar(pendiente || null);
    if (pendiente && pendiente !== tarjetas[0]) ir(pendiente);  // reanudar un borrador
})();
