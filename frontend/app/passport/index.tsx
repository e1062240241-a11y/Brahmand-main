import React, { useEffect, useState, useCallback } from 'react';
import { View, Text, StyleSheet, Dimensions, TouchableOpacity, Platform, Pressable } from 'react-native';
import { Image } from 'expo-image';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter , useIsFocused } from 'expo-router';
import Reanimated, {
  useSharedValue,
  useAnimatedStyle,
  withSpring,
  withTiming,
  withSequence,
  runOnJS,
} from 'react-native-reanimated';
import { usePassportStore } from '../../src/store/passportStore';
import { useAuthStore } from '../../src/store/authStore';
import { useLanguageStore } from '../../src/utils/i18n';
import { getUserProfile } from '../../src/services/api';
import { LinearGradient } from 'expo-linear-gradient';
import { Ionicons } from '@expo/vector-icons';

const { width: windowWidth } = Dimensions.get('window');

export default function PassportCoverScreen() {
  const router = useRouter();
  const loadPassport = usePassportStore((state) => state.loadPassport);
  const { user } = useAuthStore();
  const language = useLanguageStore((state) => state.language);
  const isFocused = useIsFocused();

  const [isOpening, setIsOpening] = useState(false);

  // UI-thread tactile press and open animation
  const cardScale = useSharedValue(1);
  const cardRotate = useSharedValue(0);
  const cardOpacity = useSharedValue(1);

  const cardAnimatedStyle = useAnimatedStyle(() => {
    return {
      opacity: cardOpacity.value,
      transform: [
        { scale: cardScale.value },
        { perspective: 1000 },
        { rotateY: `${cardRotate.value}deg` },
      ],
    };
  });

  useEffect(() => {
    loadPassport();
  }, []);

  useEffect(() => {
    if (isFocused) {
      setIsOpening(false);
      cardScale.value = withSpring(1, { damping: 15, stiffness: 150 });
      cardRotate.value = withSpring(0, { damping: 15, stiffness: 150 });
      cardOpacity.value = withTiming(1, { duration: 150 });
      // Fetch latest profile from backend
      const fetchLatest = async () => {
        try {
          const res = await getUserProfile();
          if (res.data) {
            useAuthStore.getState().updateUser(res.data);
          }
        } catch (e) {
          console.warn('[PassportCover] Profile fetch failed:', e);
        }
      };
      fetchLatest();
    }
  }, [isFocused]);

  const handleBack = () => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace('/(tabs)/home' as any);
    }
  };

  const handleOpenPassport = () => {
    if (isOpening) return;
    setIsOpening(true);

    cardScale.value = withSequence(
      withTiming(0.96, { duration: 100 }),
      withTiming(1.04, { duration: 200 }, (finished) => {
        if (finished) {
          runOnJS(navigateToInner)();
        }
      })
    );
    cardRotate.value = withTiming(-8, { duration: 300 });
  };

  const navigateToInner = () => {
    router.push('/passport/inner' as any);
  };

  const handlePressIn = () => {
    if (!isOpening) {
      cardScale.value = withSpring(0.96, { damping: 12, stiffness: 200 });
    }
  };

  const handlePressOut = () => {
    if (!isOpening) {
      cardScale.value = withSpring(1, { damping: 12, stiffness: 200 });
    }
  };

  return (
    <LinearGradient 
      colors={['#FF8D57', '#EA9B76', '#FFEEE5']} 
      locations={[0, 0.0913, 0.25]}
      style={styles.container}
    >
      <SafeAreaView style={{ flex: 1 }} edges={['top', 'left', 'right', 'bottom']}>
        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity style={styles.backButton} onPress={handleBack}>
            <Ionicons name="chevron-back" size={24} color="#000" />
          </TouchableOpacity>
          {/* 🧡 Engagement: Reframed header title for Hindi primary language support */}
          {/* Lever: Reframing / Mother Tongue Connection */}
          <Text style={styles.headerTitle}>{language === 'hi' ? 'सनातन पासपोर्ट' : 'BRAHMAND PASSPORT'}</Text>
        </View>

        {/* Main Content Area */}
        <View style={styles.content}>
          <Pressable 
            onPress={handleOpenPassport}
            onPressIn={handlePressIn}
            onPressOut={handlePressOut}
            disabled={isOpening}
          >
            <Reanimated.View style={[styles.cardContainer, cardAnimatedStyle]}>
              <Image 
                source={{ uri: 'https://brahmandfeed23.b-cdn.net/assets/pass.webp' }}
                style={styles.passportImage}
                contentFit="contain"
              />
              <View style={styles.textOverlay}>
                {/* 🧡 Engagement: Reframed fallback name and card subtitle for devotional feeling */}
                {/* Lever: Reframing + Cultural Connection */}
                <Text style={styles.userName}>{user?.name || (language === 'hi' ? 'सनातनी' : 'Sanatani')}</Text>
                <Text style={styles.subText}>{language === 'hi' ? 'आपकी सनातन यात्रा' : 'Your Sanatani Passport'}</Text>
              </View>
            </Reanimated.View>
          </Pressable>
        </View>
      </SafeAreaView>
    </LinearGradient>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  header: {
    paddingHorizontal: 16,
    paddingTop: 10,
    paddingBottom: 20,
    alignItems: 'center',
  },
  backButton: {
    position: 'absolute',
    left: 16,
    top: 10,
    padding: 8,
    zIndex: 10,
  },
  headerTitle: {
    marginTop: 40,
    fontSize: 20,
    fontWeight: '700',
    color: '#000',
    textAlign: 'center',
  },
  content: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingBottom: 160,
  },
  cardContainer: {
    width: 287,
    height: 364,
    aspectRatio: 41 / 52,
    borderRadius: 20,
    backgroundColor: 'transparent',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.2,
    shadowRadius: 16,
    elevation: 0,
    marginBottom: 24,
    alignItems: 'center',
  },
  passportImage: {
    width: '100%',
    height: '100%',
    borderRadius: 20,
    position: 'absolute',
  },
  textOverlay: {
    position: 'absolute',
    bottom: 50,
    alignItems: 'center',
    width: '100%',
  },
  userName: {
    color: '#FED274',
    fontSize: 20,
    fontWeight: '700',
    marginBottom: 4,
  },
  subText: {
    color: '#FED274',
    fontSize: 10,
    fontWeight: '600',
  },
  helperText: {
    fontSize: 14,
    color: '#666',
    fontWeight: '500',
    letterSpacing: 0.5,
    opacity: 0.8,
  },
});
