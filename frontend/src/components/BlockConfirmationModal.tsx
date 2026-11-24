import React, { useEffect } from 'react';
import { View, Text, TouchableOpacity, StyleSheet, Dimensions, Pressable, Platform, Modal } from 'react-native';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withSpring,
  withTiming,
  interpolate,
} from 'react-native-reanimated';
import { COLORS } from '../constants/theme';
import { Ionicons } from '@expo/vector-icons';

interface BlockConfirmationModalProps {
  visible: boolean;
  onClose: () => void;
  onConfirm: () => void;
  username: string;
  isBlocked: boolean;
}

const { width: SCREEN_WIDTH } = Dimensions.get('window');

export const BlockConfirmationModal: React.FC<BlockConfirmationModalProps> = ({
  visible,
  onClose,
  onConfirm,
  username,
  isBlocked,
}) => {
  const animatedValue = useSharedValue(0);

  useEffect(() => {
    if (visible) {
      animatedValue.value = withSpring(1, {
        damping: 14,
        stiffness: 140,
      });
    } else {
      animatedValue.value = withTiming(0, {
        duration: 150,
      });
    }
  }, [visible]);

  const backdropStyle = useAnimatedStyle(() => ({
    opacity: interpolate(animatedValue.value, [0, 1], [0, 0.5]),
  }));

  const dialogStyle = useAnimatedStyle(() => ({
    transform: [{ scale: interpolate(animatedValue.value, [0, 1], [0.9, 1]) }],
  }));

  if (!visible) return null;

  const title = isBlocked ? 'Unblock User' : 'Block User';
  const description = isBlocked
    ? `Are you sure you want to unblock ${username || 'this user'}? They will be able to see your posts and comments again.`
    : `Are you sure you want to block ${username || 'this user'}? You will no longer see their posts, comments, or messages.`;

  const confirmText = isBlocked ? 'Unblock' : 'Block';
  const confirmColor = isBlocked ? (COLORS.primary || '#8C36DB') : '#D32F2F';

  return (
    <Modal
      transparent
      visible={visible}
      animationType="none"
      onRequestClose={onClose}
      statusBarTranslucent
    >
      <View style={styles.modalOverlay}>
        {/* Backdrop */}
        <Animated.View style={[styles.backdrop, backdropStyle]}>
          <Pressable style={StyleSheet.absoluteFill} onPress={onClose} />
        </Animated.View>

        {/* Dialog Box */}
        <Animated.View style={[styles.dialogContainer, dialogStyle]}>
          <View style={styles.iconContainer}>
            <Ionicons
              name={isBlocked ? 'checkmark-circle-outline' : 'ban-outline'}
              size={36}
              color={confirmColor}
            />
          </View>

          <Text style={styles.title}>{title}</Text>
          <Text style={styles.description}>{description}</Text>

          <View style={styles.buttonContainer}>
            <TouchableOpacity
              style={styles.cancelButton}
              onPress={onClose}
              accessibilityRole="button"
              accessibilityLabel="Cancel block or unblock action"
            >
              <Text style={styles.cancelButtonText}>Cancel</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.confirmButton, { backgroundColor: confirmColor }]}
              onPress={() => {
                onClose();
                onConfirm();
              }}
              accessibilityRole="button"
              accessibilityLabel={`${confirmText} user`}
            >
              <Text style={styles.confirmButtonText}>{confirmText}</Text>
            </TouchableOpacity>
          </View>
        </Animated.View>
      </View>
    </Modal>
  );
};

const styles = StyleSheet.create({
  modalOverlay: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: 'transparent',
  },
  backdrop: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: '#000',
  },
  dialogContainer: {
    width: SCREEN_WIDTH - 48,
    maxWidth: 340,
    backgroundColor: '#FFFFFF',
    borderRadius: 24,
    padding: 24,
    alignItems: 'center',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.15,
    shadowRadius: 16,
    elevation: 10,
  },
  iconContainer: {
    width: 64,
    height: 64,
    borderRadius: 32,
    backgroundColor: '#FAFAFA',
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 16,
    borderWidth: 1.5,
    borderColor: '#F0F0F0',
  },
  title: {
    fontSize: 20,
    fontWeight: '700',
    color: '#1A1A1A',
    marginBottom: 10,
    textAlign: 'center',
  },
  description: {
    fontSize: 14,
    color: '#666666',
    lineHeight: 20,
    textAlign: 'center',
    marginBottom: 24,
  },
  buttonContainer: {
    flexDirection: 'row',
    width: '100%',
    gap: 12,
  },
  cancelButton: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 12,
    borderWidth: 1.5,
    borderColor: '#E5E7EB',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#FFFFFF',
  },
  cancelButtonText: {
    fontSize: 14,
    fontWeight: '600',
    color: '#4B5563',
  },
  confirmButton: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
  confirmButtonText: {
    fontSize: 14,
    fontWeight: '600',
    color: '#FFFFFF',
  },
});
