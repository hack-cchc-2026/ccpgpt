import { Component, type ReactNode } from 'react'

/** Si una pantalla falla, se muestra un aviso en su lugar y el resto de la app (menú, charla) sigue funcionando. */
export class Contencion extends Component<{ children: ReactNode }, { fallo: boolean }> {
  state = { fallo: false }

  static getDerivedStateFromError() {
    return { fallo: true }
  }

  render() {
    if (!this.state.fallo) return this.props.children
    return (
      <section className="tarjeta vidrio" role="alert">
        <h2 className="tarjeta__t">Esta pantalla no se pudo mostrar</h2>
        <p className="aviso aviso--caja">Tus datos siguen guardados. Vuelve a intentarlo o abre otra sección del menú.</p>
        <button type="button" className="btn btn--secondary btn--sm" onClick={() => this.setState({ fallo: false })}>Reintentar</button>
      </section>
    )
  }
}
