/* QRCodeScanner — Componente de leitor de QR Code usando react-native-camera.
 *
 * Props:
 *  - onScan: (code: string) => void — chamado quando QR é lido
 *  - onClose: () => void — chamado quando usuário fecha/cancela
 *  - initialOrientation: 'portrait' | 'landscape' — orientação inicial
 *
 * Behavior:
 *  - Solicita permissão de câmera ao montar
 *  - Exibe preview da câmera
 *  - Detecta códigos de barras/QR em tempo real
 *  - Chama onScan com o código quando detectado
 *  - Mostra toast de erro se permissão negada
 */

import React, { useState, useEffect } from 'react';
import { View, Text, TouchableOpacity, Alert, ToastAndroid } from 'react-native';
import { useBarcodeScanner } from 'react-native-camera';
import { PermissionsAndroid } from 'react-native';

/* Tipos */

type ScanResult = {
  code: string; // O código lido (será o code original do QR challenge)
  type: 'QR_CODE' | 'BARCODE' | 'UNKNOWN';
};

/* Componente */

export const QRCodeScanner: React.FC<{
  onScan: (code: string) => void;
  onClose: () => void;
  initialOrientation?: 'portrait' | 'landscape';
}> = ({
  onScan,
  onClose,
  initialOrientation = 'portrait',
}) => {
  const [hasPermission, setHasPermission] = useState(false);
  const [scanning, setScanning] = useState(false);

  // Solicitar permissão de câmera
  useEffect(() => {
    ;(async () => {
      const status = await PermissionsAndroid.request(
        PermissionsAndroid.PERMISSIONS.CAMERA
      );
      setHasPermission(status === 'granted');
    })();
  }, []);

  // Se permissão negada, mostrar alerta e fechar
  if (!hasPermission) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center' }}>
        <Text style={{ color: 'red' }}>Permissão de câmera negada</Text>
        <TouchableOpacity
          onPress={onClose}
          style={{ marginTop: 16, padding: 8, backgroundColor: 'blue', color: 'white' }}
        >
          <Text>Configurar Permissão</Text>
        </TouchableOpacity>
      </View>
    );
  }

  // Configurar scanner
  const barcodeScanner = useBarcodeScanner({
    orientationLock: ['portrait'],
    showFlipCameraButton: true,
    showTorchButton: true,
    rememberLastCamera: true,
  });

  // Manipular código detectado
  const handleBarcodeDetect = ({ type, data }: { type: string; data: string }) => {
    setScanning(false);
    onScan(data);
    onClose();
  };

  return (
    <View style={{ flex: 1 }}>
      {/* Header with close button */}
      <View
        style={{ padding: 16, backgroundColor: 'black', alignItems: 'flex-end' }}
      >
        <TouchableOpacity
          onPress={onClose}
          style={{ padding: 8, borderRadius: 4 }}
        >
          <Text
            style={{ color: 'white', fontWeight: 'bold' }}
          >
            Fechar
          </Text>
        </TouchableOpacity>
      </View>

      {/* Scanner preview */}
      <View style={{ flex: 1, backgroundColor: 'black' }}>
        {barcodeScanner}
      </View>

      {/* Status line */}
      <View
        style={{ padding: 16, backgroundColor: '#333', alignItems: 'center' }}
      >
        <Text
          style={{ color: '#fff', fontSize: 12 }}
        >
          {scanning ? 'Aguardando leitura...' : 'Posicione o QR Code dentro do quadrado'}
        </Text>
      </View>
    </View>
  );
};

export default QRCodeScanner;