"""Notificação no canto da tela do Windows (a que aparece perto do relógio).

Usada pela luz automática: avisa o resultado no fim e avisa se a RGE pedir login.
Não abre janela nenhuma. Se não conseguir mostrar (outro sistema, notificações desligadas),
não faz nada: o resumo continua no arquivo de registro (pasta logs).
"""

import subprocess
import sys
from xml.sax.saxutils import escape

# A "assinatura" do PowerShell, que o Windows já conhece para mostrar notificações
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"

_SCRIPT = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text>TITULO</text><text>TEXTO</text></binding></visual></toast>')
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('APPID').Show($toast)
"""


def notificar(titulo: str, texto: str) -> None:
    if sys.platform != "win32":
        return
    script = (_SCRIPT.replace("TITULO", escape(titulo).replace("'", "''"))
              .replace("TEXTO", escape(texto).replace("'", "''"))
              .replace("APPID", APP_ID))
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, timeout=30, creationflags=0x08000000)  # sem janela
    except Exception:
        pass
