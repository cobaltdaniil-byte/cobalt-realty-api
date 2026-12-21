import type {Metadata} from "next";
import Link from "next/link";
import "./globals.css";
import ThemeSync from "@/components/theme-sync";
export const metadata:Metadata={title:"Cobalt Realty — недвижимость на пяти площадках",description:"Единый каталог недвижимости, история цены и уведомления."};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="ru"><body><ThemeSync/><div className="shell"><header className="top wrap"><Link href="/" className="brand"><i>C</i> COBALT <b>REALTY</b></Link><nav><Link href="/">Каталог</Link><Link href="/map/">Карта</Link><a href="/#sources">Площадки</a><a href="/#how">Как работает</a></nav><div className="actions"><Link href="/login/" className="btn quiet">Войти</Link><Link href="/register/" className="btn primary">Регистрация</Link></div></header><main>{children}</main><footer className="footer wrap"><span>© Cobalt Realty</span><div><Link href="/privacy/">Конфиденциальность</Link><Link href="/terms/">Условия использования</Link></div></footer></div></body></html>}
